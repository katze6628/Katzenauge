"""The only way Katzenauge contacts outside services.

Every connection goes to an address that was checked first: a name that points into the
local network is refused, and the checked address itself is used, so that the name cannot
change between the check and the connection.
"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import dns.asyncresolver
import dns.exception
import dns.resolver
import dns.reversename
import httpx

from . import __version__
from .identifiers import is_public

USER_AGENT = f"Katzenauge/{__version__} (local research tool)"
MAX_BYTES = 8_000_000
MAX_REDIRECTS = 3
MIN_INTERVAL = 0.5
ROBOT_NAME = "Katzenauge"
PAGE_TYPES = "text/html, application/xhtml+xml, text/plain;q=0.8, application/pdf;q=0.8"  # seconds between requests to the same service


class SourceError(Exception):
    """A source could not be used. The message is shown to the user."""


class SourceUnavailable(SourceError):
    """Probably temporary, so another attempt makes sense."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class BlockedAddress(SourceError):
    pass


class NotFound(SourceError):
    pass


Lookup = Callable[[str, int], Awaitable[list[str]]]


async def system_lookup(host: str, port: int) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=1)
    return [str(entry[4][0]) for entry in found]


class GuardedClient:
    def __init__(
        self, transport: httpx.AsyncBaseTransport | None = None, lookup: Lookup = system_lookup
    ) -> None:
        self._lookup = lookup
        self._client = httpx.AsyncClient(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(30, connect=10),
            # Connections are opened to addresses, not names. Reusing one could mix up two
            # services that share an address.
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=0),
        )
        self._next_slot: dict[str, float] = {}
        self._cache: dict[str, tuple[float, Any]] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def checked_address(self, host: str, port: int) -> str:
        try:
            addresses = await self._lookup(host, port)
        except OSError as exc:
            raise SourceUnavailable(f"{host} could not be found. Is the internet working?") from exc
        if not addresses:
            raise SourceUnavailable(f"{host} could not be found.")
        # One private answer among public ones is suspicious enough to refuse all of them.
        if not all(is_public(ip_address(a)) for a in addresses):
            raise BlockedAddress(f"{host} points into a private network, so it was not contacted.")
        return addresses[0]

    async def _wait_turn(self, host: str) -> None:
        now = time.monotonic()
        slot = max(now, self._next_slot.get(host, 0))
        self._next_slot[host] = slot + MIN_INTERVAL
        await asyncio.sleep(slot - now)

    async def robots_allow(self, url: str) -> bool:
        """Follows robots.txt (RFC 9309). Unreachable rules mean no, missing rules mean yes."""
        parts = urlsplit(url)
        key = f"robots:{parts.netloc}"
        saved = self._cache.get(key)
        if saved is None or saved[0] < time.monotonic():
            rules = RobotFileParser()
            try:
                status, _, body = await self._get(f"https://{parts.netloc}/robots.txt", None, "text/plain")
            except SourceError:
                status, body = 503, b""
            if status == 200:
                rules.parse(body.decode("utf-8", errors="replace").splitlines())
            elif 400 <= status < 500:
                rules.parse(["User-agent: *", "Disallow:"])
            else:
                rules.parse(["User-agent: *", "Disallow: /"])
            saved = (time.monotonic() + 3600, rules)
            self._cache[key] = saved
        allowed: bool = saved[1].can_fetch(ROBOT_NAME, url)
        return allowed

    async def get_page(self, url: str) -> tuple[str, str, bytes]:
        """A web page or file for reading. Returns the final address, its type and content."""
        for _ in range(MAX_REDIRECTS + 1):
            if not await self.robots_allow(url):
                raise SourceError(
                    f"{urlsplit(url).hostname} asks tools like Katzenauge not to read this page."
                )
            status, headers, body = await self._get(url, None, PAGE_TYPES)
            if status in {301, 302, 303, 307, 308} and "location" in headers:
                url = urljoin(url, headers["location"]).replace("http://", "https://", 1)
                continue
            break
        else:
            raise SourceError("The page kept redirecting.")
        host = urlsplit(url).hostname
        if status in {404, 410}:
            raise NotFound(f"The page does not exist on {host} (anymore).")
        if status in {401, 403}:
            raise SourceError(
                f"{host} only shows this page to signed-in or approved visitors, so it was not read."
            )
        if status == 429 or status >= 500:
            raise SourceUnavailable(f"{host} could not deliver the page right now.")
        if status != 200:
            raise SourceError(f"{host} answered with an unexpected status ({status}).")
        kind = headers.get("content-type", "").split(";")[0].strip().lower()
        return url, kind, body

    async def get_json(
        self,
        url: str,
        params: list[tuple[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        if params:
            url = f"{url}?{urlencode(params)}"
        first_host = urlsplit(url).hostname
        for _ in range(MAX_REDIRECTS + 1):
            same_host = urlsplit(url).hostname == first_host
            # Keys in headers must not follow a redirect to another service.
            status, reply_headers, body = await self._get(url, headers if same_host else None)
            if status in {301, 302, 303, 307, 308} and "location" in reply_headers:
                url = urljoin(url, reply_headers["location"])
                continue
            break
        else:
            raise SourceError("The source kept redirecting.")
        host = urlsplit(url).hostname
        if status == 404:
            raise NotFound(f"{host} has no entry for this.")
        if status == 429 or status >= 500:
            wait = reply_headers.get("retry-after", "")
            reason = "is asking for a pause" if status == 429 else "has a temporary problem"
            raise SourceUnavailable(f"{host} {reason}.", float(wait) if wait.isdigit() else None)
        if status in {401, 403}:
            raise SourceError(f"{host} refused access. If you saved a key for it, check the key.")
        if status != 200:
            raise SourceError(f"{host} answered with an unexpected status ({status}).")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise SourceError(f"{host} sent an answer that could not be read.") from exc

    async def cached_json(self, url: str, seconds: float = 86_400) -> Any:
        """For reference lists that rarely change."""
        saved = self._cache.get(url)
        if saved is None or saved[0] < time.monotonic():
            saved = (time.monotonic() + seconds, await self.get_json(url))
            self._cache[url] = saved
        return saved[1]

    async def _get(
        self,
        url: str,
        headers: dict[str, str] | None,
        accept: str = "application/rdap+json, application/json",
    ) -> tuple[int, httpx.Headers, bytes]:
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme != "https" or not host or parts.username:
            raise BlockedAddress("Only plain https addresses are contacted.")
        port = parts.port or 443
        await self._wait_turn(host)
        address = await self.checked_address(host, port)
        literal = f"[{address}]" if ":" in address else address
        request = self._client.build_request(
            "GET",
            parts._replace(netloc=f"{literal}:{port}", fragment="").geturl(),
            headers={
                **(headers or {}),
                "Host": host if port == 443 else f"{host}:{port}",
                "User-Agent": USER_AGENT,
                "Accept": accept,
            },
            extensions={"sni_hostname": host},  # the certificate must still match the name
        )
        try:
            response = await self._client.send(request, stream=True)
            try:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise SourceError(f"The answer from {host} was too large.")
            finally:
                await response.aclose()
        except httpx.TimeoutException as exc:
            raise SourceUnavailable(f"{host} did not answer in time.") from exc
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"The connection to {host} failed.") from exc
        return response.status_code, response.headers, bytes(body)

    async def whois(self, server: str, query: str) -> str:
        """Ask a WHOIS server (port 43). ``query`` must already be a validated name."""
        if any(ord(c) < 32 for c in query):
            raise ValueError("control characters in WHOIS query")
        await self._wait_turn(server)
        address = await self.checked_address(server, 43)
        try:
            async with asyncio.timeout(15):
                reader, writer = await asyncio.open_connection(address, 43)
                try:
                    writer.write(f"{query}\r\n".encode())
                    await writer.drain()
                    data = bytearray()
                    while len(data) < 100_000 and (chunk := await reader.read(8192)):
                        data += chunk
                finally:
                    writer.close()
        except (OSError, TimeoutError) as exc:
            raise SourceUnavailable(f"{server} did not answer.") from exc
        return data.decode("utf-8", errors="replace")


#: Replaced in tests.
OWN_TRANSPORT: httpx.AsyncBaseTransport | None = None


async def own_service_json(url: str, params: dict[str, str]) -> Any:
    """Ask a service the user set up and named, such as their own SearXNG. It may be on their network."""
    async with httpx.AsyncClient(
        transport=OWN_TRANSPORT, trust_env=False, follow_redirects=False, timeout=30
    ) as client:
        try:
            response = await client.get(
                url, params=params, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"Your search service at {urlsplit(url).netloc} did not answer.") from exc
    if response.status_code == 403:
        raise SourceError(
            "Your SearXNG refuses JSON answers. Add json under search: formats: in its settings.yml."
        )
    if response.status_code != 200 or len(response.content) > MAX_BYTES:
        raise SourceError(f"Your search service answered with status {response.status_code}.")
    try:
        return response.json()
    except ValueError as exc:
        raise SourceError("Your search service sent an answer that could not be read.") from exc


class DnsClient:
    """Asks the DNS servers this computer is configured to use."""

    def __init__(self) -> None:
        self._resolver: dns.asyncresolver.Resolver | None = None

    async def query(self, name: str, record: str) -> list[str]:
        if self._resolver is None:
            try:
                self._resolver = dns.asyncresolver.Resolver()
            except dns.exception.DNSException as exc:
                raise SourceError("This computer has no DNS server configured.") from exc
            self._resolver.lifetime = 10
        try:
            answer = await self._resolver.resolve(name, record, search=False)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except dns.exception.DNSException as exc:
            raise SourceUnavailable(f"DNS did not answer for {name}.") from exc
        if record == "TXT":
            return sorted(b"".join(r.strings).decode(errors="replace") for r in answer)
        return sorted(r.to_text() for r in answer)

    async def reverse(self, address: str) -> list[str]:
        name = dns.reversename.from_address(address).to_text()
        return [n.rstrip(".") for n in await self.query(name, "PTR")]

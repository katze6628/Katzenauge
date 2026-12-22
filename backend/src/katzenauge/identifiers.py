"""Recognises what a person typed as a starting point."""

import re
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

import idna
from publicsuffixlist import PublicSuffixList
from pydantic import BaseModel

_ANY = PublicSuffixList(accept_unknown=False)
_ICANN = PublicSuffixList(accept_unknown=False, only_icann=True)

TargetType = Literal["domain", "ip", "document", "image", "page", "search", "username"]


class Identifier(BaseModel, frozen=True):
    type: TargetType
    value: str


class NotUsable(ValueError):
    """The input cannot be investigated. The message tells the user why."""


def is_public(address: IPv4Address | IPv6Address) -> bool:
    if isinstance(address, IPv6Address):
        inner = address.ipv4_mapped or address.sixtofour or (address.teredo[1] if address.teredo else None)
        if inner is not None and not is_public(inner):
            return False
    return address.is_global and not address.is_multicast


USERNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,38}[A-Za-z0-9])?$")


def parse(text: str) -> Identifier:
    text = text.strip()
    if text.startswith("@"):
        name = text[1:]
        if not USERNAME.fullmatch(name):
            raise NotUsable("Usernames may contain letters, digits, dots, dashes and underscores, up to 40.")
        return Identifier(type="username", value=name)
    quoted = len(text) > 2 and text[0] == text[-1] and text[0] in "\"'“”„"
    if quoted or (" " in text and "://" not in text):
        phrase = re.sub(r"\s+", " ", text.strip("\"'“”„ ")).strip()
        if not 2 <= len(phrase) <= 200 or not phrase.isprintable():
            raise NotUsable("Search phrases must be between 2 and 200 characters long.")
        return Identifier(type="search", value=phrase)
    if re.match(r"^https?://", text, re.IGNORECASE) and (page := _page(text)):
        return page
    if "://" in text:
        try:
            text = urlsplit(text).hostname or ""
        except ValueError:
            text = ""
    try:
        address = ip_address(text.strip("[]"))
    except ValueError:
        pass
    else:
        if not is_public(address):
            raise NotUsable(
                "This address is reserved for private networks or special uses, so public "
                "sources know nothing about it."
            )
        return Identifier(type="ip", value=str(address))
    if "@" in text:
        raise NotUsable("Email addresses cannot be investigated. Enter the domain after the @.")
    head, _, tail = text.partition("/")
    if (
        tail.isdigit()
        and head.replace(".", "").replace(":", "").isalnum()
        and (":" in head or head.replace(".", "").isdigit())
    ):
        raise NotUsable("Address ranges are not supported. Enter a single IP address.")
    if "." not in head:
        raise NotUsable(
            "Enter a domain such as example.com, an IP address, @username, or a phrase to search for."
        )
    return Identifier(type="domain", value=_domain(head))


def _page(text: str) -> Identifier | None:
    """A web address with a path or query is a page. One without them stands for its domain."""
    try:
        parts = urlsplit(text)
        host = parts.hostname or ""
    except ValueError:
        return None
    if parts.path in ("", "/") and not parts.query:
        return None
    if parts.username or parts.password:
        raise NotUsable("Web addresses with a user name or password cannot be read.")
    if parse(host).type == "ip":
        raise NotUsable("Enter the web address with its domain name.")
    _domain(host)  # checks the name; the page keeps its host as written, such as www.
    name = idna.encode(host.rstrip("."), uts46=True, transitional=False).decode()
    netloc = name if parts.port in (None, 80, 443) else f"{name}:{parts.port}"
    # Pages are always read over https.
    return Identifier(
        type="page", value=urlunsplit(("https", netloc, parts.path or "/", parts.query, ""))[:2000]
    )


def _domain(text: str) -> str:
    try:
        name = idna.encode(text.rstrip("."), uts46=True, transitional=False).decode()
    except idna.IDNAError as exc:
        raise NotUsable("This is not a valid domain name. Check it for typing mistakes.") from exc
    name = name.removeprefix("www.")
    if _ANY.privatesuffix(name) is None:
        raise NotUsable("This is not a public domain name. Check the ending, such as .com or .de.")
    return name


def registered_domain(name: str) -> str:
    """The part that was registered with a registry: blog.example.co.uk -> example.co.uk"""
    return _ICANN.privatesuffix(name) or name

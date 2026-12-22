import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from katzenauge.ai.ollama import OllamaProvider
from katzenauge.ai.service import AIService
from katzenauge.app import create_app
from katzenauge.config import Config
from katzenauge.net import GuardedClient, SourceUnavailable
from katzenauge.services import Services


class FakeOllama:
    """Answers like Ollama's HTTP API. Used only by tests."""

    def __init__(self) -> None:
        self.running = True
        self.reply = '{"sum": 42}'
        self.requests: list[dict] = []
        #: Replies by the kind of answer asked for. A list is used up one by one.
        self.answers: dict[str, object] = {
            "FollowUp": {"enough": True, "choices": []},
            "Names": {"people": [], "organizations": [], "places": [], "topics": []},
            "Vision": {"description": "", "objects": [], "location_clues": [], "time_clues": []},
            "Analysis": {
                "summary": [{"text": "The site is hosted by EXAMPLE-AS.", "evidence": ["E-001"]}],
                "interpretations": [],
                "hypotheses": [],
                "open_questions": [],
            },
        }
        self.models = {
            "text:8b": {"capabilities": ["completion"], "ctx": 4096},
            "eyes:12b": {"capabilities": ["completion", "vision"], "ctx": 131072},
            "big:cloud": {"capabilities": ["completion"], "ctx": 131072},
            "sneaky:latest": {"capabilities": ["completion"], "ctx": 4096, "remote": "ollama.com"},
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if not self.running:
            raise httpx.ConnectError("refused", request=request)
        body = json.loads(request.content) if request.content else {}
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "9.9.9"})
        if path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": n,
                            "size": 5_000_000_000,
                            "digest": n,
                            "details": {"parameter_size": "8B", "quantization_level": "Q4_K_M"},
                        }
                        for n in self.models
                    ]
                },
            )
        if path == "/api/show":
            m = self.models[body["model"]]
            extra = {"remote_host": m["remote"]} if "remote" in m else {}
            return httpx.Response(
                200,
                json={
                    "capabilities": m["capabilities"],
                    **extra,
                    "model_info": {"general.architecture": "x", "x.context_length": m["ctx"]},
                },
            )
        if path == "/api/chat":
            self.requests.append(body)
            answer = self.answers.get(body.get("format", {}).get("title"), self.reply)
            if isinstance(answer, list):
                answer = answer.pop(0)
            if isinstance(answer, httpx.Response):
                return answer
            content = answer if isinstance(answer, str) else json.dumps(answer)
            return httpx.Response(
                200,
                json={
                    "message": {"content": content},
                    "total_duration": 1_500_000_000,
                    "eval_count": 9,
                },
            )
        if path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "text:8b", "size": 100, "size_vram": 75}]})
        return httpx.Response(404, json={"error": "nope"})


RDAP_COMPANY = [
    "vcard",
    [["version", {}, "text", "4.0"], ["kind", {}, "text", "org"], ["fn", {}, "text", "Example Hosting GmbH"]],
]
RDAP_PERSON = [
    "vcard",
    [
        ["kind", {}, "text", "individual"],
        ["fn", {}, "text", "Erika Mustermann"],
        ["adr", {}, "text", ["", "", "Geheime Str. 1", "Berlin", "", "", "DE"]],
        ["email", {}, "text", "erika@private.example"],
    ],
]


class FakeInternet:
    """Stands in for the public services. Reply shapes follow their documentation and live samples."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.addresses: dict[str, list[str]] = {}
        self.failures: dict[str, list[httpx.Response]] = {}
        self.replies: dict[tuple[str, str], object] = {
            ("data.iana.org", "/rdap/dns.json"): {
                "services": [[["com", "net"], ["https://rdap.registry.test/v1"]]]
            },
            ("data.iana.org", "/rdap/ipv4.json"): {
                "services": [[["93.0.0.0/8"], ["http://insecure.test/", "https://rdap.ips.test/"]]]
            },
            ("rdap.registry.test", "/v1/domain/example.com"): {
                "status": ["active"],
                "nameservers": [{"ldhName": "A.NS.EXAMPLE.NET"}],
                "events": [{"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"}],
                "entities": [
                    {
                        "roles": ["registrar"],
                        "vcardArray": ["vcard", [["fn", {}, "text", "Good Names Inc."]]],
                    },
                    {"roles": ["registrant"], "vcardArray": RDAP_PERSON},
                ],
            },
            ("rdap.ips.test", "/ip/93.184.216.34"): {
                "startAddress": "93.184.216.0",
                "endAddress": "93.184.216.255",
                "name": "EX-NET",
                "country": "DE",
                "entities": [{"roles": ["registrant"], "vcardArray": RDAP_COMPANY}],
            },
            ("stat.ripe.net", "/data/prefix-overview/data.json"): {
                "data": {
                    "announced": True,
                    "resource": "93.184.216.0/24",
                    "asns": [{"asn": 64500, "holder": "EXAMPLE-AS"}],
                }
            },
            ("stat.ripe.net", "/data/maxmind-geo-lite/data.json"): {
                "data": {
                    "located_resources": [
                        {
                            "locations": [
                                {
                                    "country": "NL",
                                    "city": "",
                                    "latitude": 52.38,
                                    "longitude": 4.89,
                                    "covered_percentage": 100.0,
                                }
                            ]
                        }
                    ]
                }
            },
            ("api.certspotter.com", "/v1/issuances"): [
                {"id": "1", "dns_names": ["*.example.com", "example.com", "shop.example.com"]},
                {"id": "2", "dns_names": ["mail.example.com", "other.test", "notexample.com"]},
            ],
            ("api.abuseipdb.com", "/api/v2/check"): {
                "data": {"abuseConfidenceScore": 12, "totalReports": 3, "isp": "X"}
            },
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host = request.headers["host"]
        if self.failures.get(host):
            return self.failures[host].pop(0)
        reply = self.replies.get((host, request.url.path))
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(404) if reply is None else httpx.Response(200, json=reply)

    async def lookup(self, host: str, port: int) -> list[str]:
        return self.addresses.get(host, ["8.8.8.8"])

    def hosts(self) -> set[str]:
        return {r.headers["host"] for r in self.requests}


class FakeDns:
    def __init__(self) -> None:
        self.gate: asyncio.Event | None = None
        self.broken = False
        self.records = {
            ("example.com", "A"): ["93.184.216.34"],
            ("example.com", "MX"): ["10 mail.example.net."],
            ("example.com", "NS"): ["a.ns.example.net.", "b.ns.example.net."],
            ("example.com", "TXT"): ["v=spf1 -all"],
        }

    async def query(self, name: str, record: str) -> list[str]:
        if self.gate is not None:
            await self.gate.wait()
        if self.broken:
            raise SourceUnavailable("DNS did not answer.")
        return self.records.get((name, record), [])

    async def reverse(self, address: str) -> list[str]:
        return []


@pytest.fixture
def ollama():
    return FakeOllama()


@pytest.fixture
def internet():
    return FakeInternet()


@pytest.fixture
def dns():
    return FakeDns()


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


@pytest.fixture
def build(ollama, internet, dns, monkeypatch):
    """Creates the services with every outside connection replaced."""
    monkeypatch.setattr("katzenauge.net.MIN_INTERVAL", 0)
    create = Services.create  # a test may replace it with this very fixture

    def make(config: Config) -> Services:
        services = create(
            config,
            AIService(False, lambda url: OllamaProvider(url, httpx.MockTransport(ollama))),
            GuardedClient(httpx.MockTransport(internet), internet.lookup),
            dns,
        )
        services.engine._delay = lambda attempt: 0
        return services

    return make


@pytest.fixture
def client(config, build):
    with TestClient(
        create_app(config, build),
        base_url="http://127.0.0.1:8420",
        headers={"X-Katzenauge": "1"},
        raise_server_exceptions=False,
    ) as c:
        yield c

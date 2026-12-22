import asyncio
import json
import sqlite3
import time
from ipaddress import ip_address

import httpx
import pytest
from fastapi.testclient import TestClient

from katzenauge.app import create_app
from katzenauge.identifiers import Identifier, NotUsable, is_public, parse, registered_domain
from katzenauge.modules.domains import parse_whois
from katzenauge.net import BlockedAddress, GuardedClient, SourceError, SourceUnavailable
from katzenauge.settings_store import ResearchSettings

API = "/api/v1"


def start(client, points=("example.com",), **extra):
    response = client.post(f"{API}/investigations", json={"starting_points": list(points), **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def wait(client, identifier, *states):
    for _ in range(500):
        data = client.get(f"{API}/investigations/{identifier}").json()
        if data["status"] in (states or ("completed", "cancelled")):
            return data
        time.sleep(0.01)
    raise AssertionError(f"still {data['status']}: {data['tasks']}")


def until_running(client, identifier, step):
    for _ in range(500):
        tasks = client.get(f"{API}/investigations/{identifier}").json()["tasks"]
        if any(t["step"] == step and t["status"] == "running" for t in tasks):
            return
        time.sleep(0.01)
    raise AssertionError("the step never started")


def act(client, identifier, action):
    return client.post(f"{API}/investigations/{identifier}/{action}")


# --- starting points ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("example.com", "domain", "example.com"),
        (" https://www.Example.com:443/ ", "domain", "example.com"),
        ("https://www.Example.com/a?b#c", "page", "https://www.example.com/a?b"),
        ("@octo.cat", "username", "octo.cat"),
        ("exa mple.com", "search", "exa mple.com"),
        ('"acme corp"', "search", "acme corp"),
        ("example.com/path", "domain", "example.com"),
        ("bücher.de", "domain", "xn--bcher-kva.de"),
        ("8.8.8.8", "ip", "8.8.8.8"),
        ("[2001:4860:4860:0::8888]", "ip", "2001:4860:4860::8888"),
        ("http://[2001:4860:4860::8888]/", "ip", "2001:4860:4860::8888"),
    ],
)
def test_starting_points_are_recognised(text, kind, value):
    assert parse(text) == Identifier(type=kind, value=value)


@pytest.mark.parametrize(
    "text",
    [
        "192.168.1.1",
        "127.0.0.1",
        "10.0.0.0/8",
        "::1",
        "::ffff:127.0.0.1",
        "fe80::1%eth0",
        "someone",
        "a@example.com",
        "localhost",
        "router.local",
        "@bad name!",
        "example.com\r\nx",
        "com",
        "co.uk",
        "http://",
        "-a.com",
        "a..com",
    ],
)
def test_unusable_starting_points_are_explained(text):
    with pytest.raises(NotUsable, match=r"\w+"):
        parse(text)


def test_registered_domain():
    assert registered_domain("shop.example.co.uk") == "example.co.uk"
    assert registered_domain("me.github.io") == "github.io"


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",  # noqa: S104
        "224.0.0.1",
        "::1",
        "fd00::1",  # noqa: S104
        "::ffff:10.0.0.1",
        "2002:7f00:1::",
    ],
)
def test_private_addresses_are_recognised(address):
    assert not is_public(ip_address(address))


# --- network guard --------------------------------------------------------------


def fetch(internet, url, **extra):
    async def go():
        client = GuardedClient(httpx.MockTransport(internet), internet.lookup)
        try:
            return await client.get_json(url, **extra)
        finally:
            await client.close()

    return asyncio.run(go())


@pytest.mark.parametrize("answers", [["127.0.0.1"], ["8.8.8.8", "192.168.0.1"]])
def test_names_that_point_inside_are_not_contacted(internet, answers):
    internet.addresses["evil.test"] = answers
    with pytest.raises(BlockedAddress):
        fetch(internet, "https://evil.test/")
    assert internet.requests == []


def test_connection_uses_the_checked_address_and_the_real_name(internet):
    internet.replies["ok.test", "/a"] = {"x": 1}
    assert fetch(internet, "https://ok.test/a") == {"x": 1}
    request = internet.requests[0]
    assert request.url.host == "8.8.8.8"
    assert request.headers["host"] == "ok.test"
    assert request.extensions["sni_hostname"] == "ok.test"


@pytest.mark.parametrize("target", ["http://ok.test/", "https://127.0.0.1/", "file:///etc/passwd"])
def test_redirects_are_checked_too(internet, target):
    internet.addresses["127.0.0.1"] = ["127.0.0.1"]
    internet.failures["start.test"] = [httpx.Response(302, headers={"location": target})]
    with pytest.raises(BlockedAddress):
        fetch(internet, "https://start.test/")
    assert len(internet.requests) == 1


def test_keys_do_not_follow_redirects_to_other_services(internet):
    internet.failures["a.test"] = [httpx.Response(302, headers={"location": "https://b.test/x"})]
    internet.replies["b.test", "/x"] = {}
    fetch(internet, "https://a.test/", headers={"Key": "secret"})
    assert "key" in internet.requests[0].headers
    assert "key" not in internet.requests[1].headers


def test_endless_redirects_and_huge_answers_are_stopped(internet, monkeypatch):
    internet.failures["loop.test"] = [
        httpx.Response(302, headers={"location": "https://loop.test/"}) for _ in range(9)
    ]
    with pytest.raises(SourceError, match="redirecting"):
        fetch(internet, "https://loop.test/")
    monkeypatch.setattr("katzenauge.net.MAX_BYTES", 5)
    internet.replies["big.test", "/"] = "x" * 50
    with pytest.raises(SourceError, match="too large"):
        fetch(internet, "https://big.test/")


def test_busy_source_reports_how_long_to_wait(internet):
    internet.failures["busy.test"] = [httpx.Response(429, headers={"retry-after": "7"})]
    with pytest.raises(SourceUnavailable) as info:
        fetch(internet, "https://busy.test/")
    assert info.value.retry_after == 7


# --- a whole investigation ----------------------------------------------------------


def test_domain_investigation(client, internet):
    data = wait(client, start(client, objective="Who runs it?"))
    assert data["status"] == "completed"
    assert data["steps_failed"] == 0
    assert {t["step"] for t in data["tasks"]} == {
        "domain.registration",
        "domain.dns",
        "domain.certificates",
        "ip.routing",
        "ip.registration",
        "ip.reverse",
        "ip.location",
        "research.compare",
    }
    assert [e["id"] for e in data["evidence"]] == [f"E-{n:03}" for n in range(1, len(data["evidence"]) + 1)]
    statements = "\n".join(e["statement"] for e in data["evidence"])
    assert "registered through Good Names Inc. since 1995-08-14" in statements
    assert "belongs to the network of EXAMPLE-AS (AS64500)" in statements
    assert "mention 2 further names under example.com: mail.example.com, shop.example.com" in statements
    assert "SPF against forged email, but no DMARC" in statements
    ids = {e["id"] for e in data["evidence"]}
    assert data["relations"] and all(r["evidence"] in ids for r in data["relations"])
    location = next(e for e in data["evidence"] if e["topic"] == "location")
    assert "estimated to be in Netherlands" in location["statement"]
    assert location["confidence"] == "low" and "52.38" not in json.dumps(location)


def test_private_people_in_registry_records_are_not_stored(client, config):
    identifier = start(client)
    wait(client, identifier)
    text = client.get(f"{API}/investigations/{identifier}/export").text
    assert "Mustermann" not in text and "private.example" not in text and "Geheime" not in text
    assert "Example Hosting GmbH" in text  # organizations are kept


def test_quick_scope_and_unticked_steps_contact_fewer_services(client, internet):
    wait(client, start(client, scope="quick", skipped_steps=["domain.registration"]))
    assert "api.certspotter.com" not in internet.hosts()
    assert "rdap.registry.test" not in internet.hosts()


def test_reputation_needs_a_key(client, internet):
    def plan():
        groups = client.post(f"{API}/plan", json={"starting_points": ["8.8.8.8"]}).json()["groups"]
        return next(s["ready"] for s in groups[0]["steps"] if s["step"] == "ip.reputation")

    assert plan() is False
    client.patch(f"{API}/settings/sources", json={"abuseipdb_key": "secret-key-123"})
    assert plan() is True
    data = wait(client, start(client, ["93.184.216.34"]))
    assert any("reported 3 times" in e["statement"] for e in data["evidence"])
    assert "secret-key-123" not in json.dumps(data)


def test_plan_explains_bad_input_and_creation_refuses_it(client):
    plan = client.post(f"{API}/plan", json={"starting_points": ["example.com", "192.168.0.1"]}).json()
    assert [t["value"] for t in plan["targets"]] == ["example.com"]
    assert "private" in plan["problems"][0]["message"]
    assert [g["follow_up"] for g in plan["groups"]] == [False, True]
    response = client.post(f"{API}/investigations", json={"starting_points": ["192.168.0.1"]})
    assert response.status_code == 422
    assert client.get(f"{API}/investigations").json() == []


def test_nothing_selected_creates_nothing(client):
    response = client.post(
        f"{API}/investigations",
        json={
            "starting_points": ["example.com"],
            "scope": "quick",
            "skipped_steps": ["domain.dns", "domain.registration"],
        },
    )
    assert response.status_code == 422
    assert client.get(f"{API}/investigations").json() == []


# --- errors, limits and control --------------------------------------------------------


def test_temporary_errors_are_retried(client, internet):
    internet.failures["api.certspotter.com"] = [httpx.Response(503), httpx.Response(503)]
    data = wait(client, start(client))
    task = next(t for t in data["tasks"] if t["step"] == "domain.certificates")
    assert (task["status"], task["attempts"]) == ("done", 3)


def test_failed_steps_are_visible_and_can_be_repeated(client, internet):
    internet.failures["api.certspotter.com"] = [httpx.Response(503)] * 3
    identifier = start(client)
    data = wait(client, identifier)
    assert data["status"] == "completed" and data["steps_failed"] == 1
    failed = next(t for t in data["tasks"] if t["status"] == "failed")
    assert "temporary problem" in failed["message"]
    before = len(data["evidence"])
    assert act(client, identifier, "retry").status_code == 200
    data = wait(client, identifier)
    assert data["steps_failed"] == 0 and len(data["evidence"]) == before + 1
    assert act(client, identifier, "retry").status_code == 409


def test_unexpected_answers_do_not_break_the_investigation(client, internet):
    internet.replies["stat.ripe.net", "/data/prefix-overview/data.json"] = ["surprise"]
    data = wait(client, start(client))
    failed = [t for t in data["tasks"] if t["status"] == "failed"]
    assert [t["step"] for t in failed] == ["ip.routing"]
    assert data["status"] == "completed"


def test_long_requested_waits_are_not_sat_out(client, internet):
    internet.failures["api.certspotter.com"] = [httpx.Response(429, headers={"retry-after": "3600"})]
    data = wait(client, start(client))
    task = next(t for t in data["tasks"] if t["step"] == "domain.certificates")
    assert task["status"] == "failed" and "60 minutes" in task["message"]


LIMITS = {"max_minutes": 5, "max_sources": 50, "max_tasks": 50, "max_depth": 3}


@pytest.mark.parametrize(
    ("limit", "check"),
    [
        ({"max_depth": 1}, lambda d: not [t for t in d["tasks"] if t["step"].startswith("ip.")]),
        ({"max_tasks": 2}, lambda d: d["steps_total"] == 3),
        (
            {"max_sources": 1},
            lambda d: "limit of 1 sources" in d["note"] and any(t["status"] == "skipped" for t in d["tasks"]),
        ),
    ],
)
def test_limits_are_enforced(client, limit, check):
    assert check(wait(client, start(client, limits={**LIMITS, **limit})))


def test_pause_resume_and_cancel(client, dns):
    dns.gate = asyncio.Event()
    identifier = start(client)
    assert act(client, identifier, "resume").status_code == 409
    until_running(client, identifier, "domain.dns")
    assert act(client, identifier, "pause").json()["status"] == "pausing"
    client.portal.call(dns.gate.set)  # the running step may finish, but no new one starts
    paused = wait(client, identifier, "paused")
    assert any(t["status"] == "pending" for t in paused["tasks"])
    assert paused["evidence"]
    dns.gate = None
    act(client, identifier, "resume")
    done = wait(client, identifier)
    assert done["status"] == "completed"
    before = [(e["id"], e["statement"]) for e in paused["evidence"]]
    assert [(e["id"], e["statement"]) for e in done["evidence"]][: len(before)] == before
    assert act(client, identifier, "cancel").status_code == 409


def test_pause_does_not_wait_for_another_attempt(client, internet):
    client.app.state.services.engine._delay = lambda attempt: 50
    internet.failures["api.certspotter.com"] = [httpx.Response(503)]
    identifier = start(client)
    for _ in range(500):
        tasks = client.get(f"{API}/investigations/{identifier}").json()["tasks"]
        if [t["status"] for t in tasks].count("waiting") == 1:
            break
        time.sleep(0.01)
    act(client, identifier, "pause")
    data = wait(client, identifier, "paused")
    assert next(t["status"] for t in data["tasks"] if t["step"] == "domain.certificates") == "pending"
    act(client, identifier, "resume")
    assert wait(client, identifier)["steps_failed"] == 0


def test_cancel_interrupts_running_steps(client, dns):
    dns.gate = asyncio.Event()  # never opened: the step would hang
    identifier = start(client)
    data = act(client, identifier, "cancel").json()
    assert data["status"] == "cancelled"
    assert not [t for t in data["tasks"] if t["status"] in ("pending", "running")]


def test_continues_after_the_program_was_closed(config, build, dns):
    def open_app():
        return TestClient(
            create_app(config, build), base_url="http://127.0.0.1", headers={"X-Katzenauge": "1"}
        )

    dns.gate = asyncio.Event()
    with open_app() as first:
        identifier = start(first)
    dns.gate = None
    with open_app() as second:
        data = second.get(f"{API}/investigations/{identifier}").json()
        assert data["status"] == "paused" and "closed" in data["note"]
        act(second, identifier, "resume")
        assert wait(second, identifier)["steps_failed"] == 0


def test_time_limit_interrupts(client, dns, monkeypatch):
    dns.gate = asyncio.Event()
    monkeypatch.setattr(ResearchSettings, "max_minutes", 0.002, raising=False)
    original = ResearchSettings.model_validate.__func__
    monkeypatch.setattr(
        ResearchSettings,
        "model_validate",
        classmethod(lambda cls, v: original(cls, v).model_copy(update={"max_minutes": 0.002})),
    )
    data = wait(client, start(client))
    assert "time limit" in data["note"]


def test_delete_removes_everything(client, config, dns):
    keep = start(client, ["8.8.8.8"])
    wait(client, keep)
    dns.gate = asyncio.Event()
    running = start(client)  # deleting works while it is running, too
    assert client.delete(f"{API}/investigations/{running}").status_code == 204
    assert client.get(f"{API}/investigations/{running}").status_code == 404
    assert act(client, running, "resume").status_code == 404
    with sqlite3.connect(config.database_path) as raw:
        for table in ("tasks", "evidence", "entities", "relations"):
            owners = {o for (o,) in raw.execute(f"select investigation_id from {table}")}  # noqa: S608
            assert owners <= {keep}, table
        assert raw.execute(
            "select count(*) from evidence_entities where evidence_id not in (select id from evidence)"
        ).fetchone() == (0,)


def test_changes_are_announced(config, build):
    async def go():
        config.prepare_directories()
        from katzenauge.db import migrate

        await asyncio.to_thread(migrate, config.database_path)
        services = build(config)
        identifier = await services.engine.create(
            name="x",
            objective="",
            targets=[parse("example.com")],
            scope="quick",
            skipped=[],
            limits=ResearchSettings(),
        )
        seen = 0
        async with asyncio.timeout(10):
            async for _ in services.engine.changes(identifier):
                seen += 1
                if await services.engine._status(identifier) == "completed":
                    break
        await services.close()
        return seen

    assert asyncio.run(go()) >= 1


def test_export_is_complete_and_safely_named(client):
    identifier = start(client, name='Größe "../x"')
    data = wait(client, identifier)
    response = client.get(f"{API}/investigations/{identifier}/export")
    assert response.headers["content-disposition"] == 'attachment; filename="katzenauge-Gr-e-..-x.json"'
    assert response.json()["investigation"]["evidence"] == data["evidence"]
    assert response.json()["format_version"] == 2


def test_lists_for_the_dashboard(client):
    identifier = start(client)
    wait(client, identifier)
    entry = client.get(f"{API}/investigations").json()[0]
    assert entry["steps_total"] == entry["steps_ended"] == 8
    recent = client.get(f"{API}/evidence/recent?limit=2").json()
    assert len(recent) == 2 and recent[0]["investigation_id"] == identifier


def test_whois_reads_only_harmless_lines():
    text = (
        "% notice\nDomain: x.xy\nRegistrar: Shop Ltd\nRegistrant Name: Erika\nNserver: a.b\n"
        "nserver: c.d\nCreation Date: 2020-01-02T03:04:05Z\nperson: Max\n"
    )
    assert parse_whois(text) == {
        "Registrar": "Shop Ltd",
        "Name servers": "a.b, c.d",
        "Registered": "2020-01-02",
    }

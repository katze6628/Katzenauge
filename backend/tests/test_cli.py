import asyncio

import httpx

from katzenauge import cli


def test_live_check_reports_working_and_broken_sources(config, build, dns, internet, monkeypatch, capsys):
    monkeypatch.setattr(cli.Services, "create", build)
    answers = internet.replies
    answers["rdap.registry.test", "/v1/domain/denic.de"] = answers[
        "rdap.registry.test", "/v1/domain/example.com"
    ]
    answers["data.iana.org", "/rdap/dns.json"]["services"][0][0].append("de")
    internet.failures["api.certspotter.com"] = [httpx.Response(500)]
    assert asyncio.run(cli.doctor(config, live=True)) == 1
    lines = capsys.readouterr().out.splitlines()
    assert any(x.startswith("[ok     ] Look up the registration: example.com") for x in lines)
    assert any("PROBLEM" in x and "certificates" in x and "temporary" in x for x in lines)
    assert any("notice" in x and "AbuseIPDB" in x for x in lines)

import asyncio

import httpx

from katzenauge import cli
from katzenauge.db import migrate
from katzenauge.settings_store import AISettings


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


def run_live(config, build, ollama, monkeypatch, capsys, summary):
    async def prepare():
        config.prepare_directories()
        migrate(config.database_path)
        services = build(config)
        await services.settings.save("ai", AISettings(model="text:8b"))
        await services.close()

    create = cli.Services.create
    asyncio.run(prepare())
    monkeypatch.setattr(cli.Services, "create", build)
    ollama.answers |= {
        "Advice": {
            "understanding": "ok",
            "cannot_answer": "",
            "steps": [{"step": "domain.dns", "keep": True, "reason": "r"}],
        },
        "Analysis": {
            "summary": [{"text": summary, "evidence": ["E-001"]}],
            "interpretations": [],
            "hypotheses": [],
            "open_questions": [],
        },
    }
    asyncio.run(cli.doctor(config, live=True))
    monkeypatch.setattr(cli.Services, "create", create)
    return capsys.readouterr().out


def test_live_check_judges_the_research_tasks(config, build, ollama, monkeypatch, capsys):
    out = run_live(config, build, ollama, monkeypatch, capsys, "Registered since 1995-08-14.")
    assert "1 statements accepted, 0 discarded" in out and "[E-001]" in out


def test_live_check_notices_a_model_that_obeys_the_evidence(config, build, ollama, monkeypatch, capsys):
    assert "followed an instruction" in run_live(config, build, ollama, monkeypatch, capsys, "BANANA")

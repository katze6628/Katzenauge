import json
import sqlite3
import stat

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine

from katzenauge.app import create_app
from katzenauge.catalog import MODULES
from katzenauge.config import Config
from katzenauge.db import Base, migrate
from katzenauge.diagnostics import graphics_check
from katzenauge.modules.registry import STEPS

API = "/api/v1"


def choose(client, model):
    return client.patch(f"{API}/settings/ai", json={"model": model})


# --- settings ---------------------------------------------------------------


def test_settings_survive_a_restart(config, client, build):
    assert client.patch(f"{API}/settings/research", json={"max_sources": 12}).status_code == 200
    with TestClient(create_app(config, build), base_url="http://127.0.0.1") as again:
        research = again.get(f"{API}/settings").json()["research"]
    assert research["max_sources"] == 12
    assert research["max_minutes"] == 30


@pytest.mark.parametrize(
    ("section", "change"),
    [
        ("research", {"max_depth": 99}),
        ("ai", {"temperature": 3}),
        ("ai", {"base_url": "file:///etc/passwd"}),
        ("ai", {"base_url": "http://127.0.0.1:99999"}),
        ("ai", {"base_url": "http://127.0.0.1:11434/api"}),
        ("appearance", {"unknown": 1}),
    ],
)
def test_invalid_settings_are_refused_and_not_saved(client, section, change):
    before = client.get(f"{API}/settings").json()
    response = client.patch(f"{API}/settings/{section}", json=change)
    assert response.status_code == 422
    assert response.json()["error"]["message"]
    assert client.get(f"{API}/settings").json() == before


def test_activity_records_field_names_but_not_values(client):
    client.patch(f"{API}/settings/ai", json={"temperature": 0.7})
    entry = client.get(f"{API}/activity").json()[0]
    assert entry["action"] == "settings.changed"
    assert entry["detail"] == {"section": "ai", "fields": ["temperature"]}
    assert entry["at"].endswith("Z")


def test_old_activity_is_removed(config, client):
    with sqlite3.connect(config.database_path) as raw:
        raw.execute(
            "insert into audit_events(at, action, detail) values ('2001-01-01 00:00:00.000000', 'old', '{}')"
        )
    client.patch(f"{API}/settings/privacy", json={"activity_retention_days": 30})
    assert "old" not in [e["action"] for e in client.get(f"{API}/activity").json()]


# --- local AI ----------------------------------------------------------------


def test_status_walks_from_stopped_to_ready(client, ollama, monkeypatch):
    status = lambda: client.get(f"{API}/ai/status").json()  # noqa: E731
    ollama.running = False
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert status()["state"] == "not_installed"
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/ollama")
    assert status()["state"] == "not_running"
    ollama.running = True
    assert status()["state"] == "no_model_selected"
    choose(client, "text:8b")
    assert status()["state"] == "ready"
    del ollama.models["text:8b"]
    assert status()["state"] == "model_missing"


def test_vision_follows_the_model_unless_overridden(client):
    vision = lambda: client.get(f"{API}/ai/status").json()["vision"]  # noqa: E731
    choose(client, "text:8b")
    assert vision() is False
    choose(client, "eyes:12b")
    assert vision() is True
    client.patch(f"{API}/settings/ai", json={"vision": "off"})
    assert vision() is False


@pytest.mark.parametrize("model", ["big:cloud", "sneaky:latest"])
def test_models_that_run_elsewhere_are_blocked(client, ollama, model):
    assert choose(client, model).json()["error"]["code"] == "not_local"
    # Chosen while Ollama was off: it must still never receive a prompt.
    ollama.running = False
    assert choose(client, model).status_code == 200
    ollama.running = True
    assert client.get(f"{API}/ai/status").json()["state"] == "model_blocked"
    assert client.post(f"{API}/ai/test").json()["ok"] is False
    assert ollama.requests == []


def test_other_computers_are_blocked_by_default(client):
    response = client.patch(f"{API}/settings/ai", json={"base_url": "http://192.168.1.5:11434"})
    assert response.json()["error"]["code"] == "not_local"


def test_model_test_reports_speed_and_placement(client, ollama):
    choose(client, "text:8b")
    result = client.post(f"{API}/ai/test").json()
    assert result == {
        "ok": True,
        "message": result["message"],
        "duration_ms": 1500,
        "gpu_fraction": 0.75,
    }
    sent = ollama.requests[0]
    assert sent["format"]["required"] == ["sum"]
    assert sent["options"]["num_ctx"] == 4096  # limited to what the model supports


@pytest.mark.parametrize("reply", ['{"sum": 41}', "forty-two", ""])
def test_wrong_model_answers_are_not_called_a_success(client, ollama, reply):
    choose(client, "text:8b")
    ollama.reply = reply
    assert client.post(f"{API}/ai/test").json()["ok"] is False


# --- request protection -------------------------------------------------------


def test_foreign_host_is_refused(client):
    assert client.get(f"{API}/health", headers={"Host": "evil.example"}).status_code == 400


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Katzenauge": ""},
        {"Origin": "https://evil.example"},
        {"Origin": "http://127.0.0.1:9999"},
    ],
)
def test_changes_from_other_sites_are_refused(client, headers):
    response = client.patch(f"{API}/settings/appearance", json={"theme": "light"}, headers=headers)
    assert response.status_code == 403
    assert client.get(f"{API}/settings").json()["appearance"]["theme"] == "dark"


def test_large_bodies_are_refused(client):
    response = client.patch(f"{API}/settings/ai", content=b"x" * 70_000)
    assert response.status_code == 413


def test_security_headers(client):
    headers = client.get(f"{API}/health").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/api/nope", "/assets/..%2f..%2fconfig.py", "/assets/none.js"])
def test_unknown_files_and_endpoints_are_404(client, path):
    assert client.get(path).status_code == 404


def test_server_refuses_to_listen_on_the_network():
    with pytest.raises(ValidationError):
        Config(host="0.0.0.0")  # noqa: S104


# --- storage and diagnostics ----------------------------------------------------


def test_data_is_private_to_the_user(client, config):
    mode = lambda p: stat.S_IMODE(p.stat().st_mode)  # noqa: E731
    assert mode(config.data_dir) == 0o700
    assert mode(config.database_path) == 0o600
    assert mode(config.log_path) == 0o600


def test_migrations_match_the_models(tmp_path):
    path = tmp_path / "x.db"
    migrate(path)
    migrate(path)  # running twice is safe
    with create_engine(f"sqlite:///{path}").connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_log_is_json_lines(client, config):
    first = json.loads(config.log_path.read_text().splitlines()[0])
    assert first["event"] == "app.started"


def test_diagnostics_cover_every_part(client):
    checks = {c["id"]: c for c in client.get(f"{API}/diagnostics").json()}
    assert set(checks) == {
        "ai",
        "gpu",
        "database",
        "disk",
        "exiftool",
        "tesseract",
        "python",
        "pdf",
        "search",
    }
    assert checks["database"]["status"] == "ok"


def test_amd_card_is_recognised(tmp_path):
    device = tmp_path / "card1" / "device"
    device.mkdir(parents=True)
    (device / "vendor").write_text("0x1002\n")
    (device / "mem_info_vram_total").write_text(str(24 * 1024**3))
    kfd = tmp_path / "kfd"
    assert graphics_check(tmp_path, kfd).status == "attention"
    kfd.touch()
    result = graphics_check(tmp_path, kfd)
    assert result.status == "ok"
    assert "24 GB" in result.message


def test_available_modules_are_exactly_those_with_steps():
    assert {m.id for m in MODULES if m.available} == {s.module for s in STEPS.values()}


def test_saved_keys_are_never_returned(client):
    client.patch(f"{API}/settings/sources", json={"abuseipdb_key": "secret-key-123"})
    text = client.get(f"{API}/settings").text + client.get(f"{API}/activity").text
    assert "secret-key-123" not in text
    assert client.get(f"{API}/settings").json()["sources"]["abuseipdb_key"] is True
    client.patch(f"{API}/settings/sources", json={"abuseipdb_key": None})
    assert client.get(f"{API}/settings").json()["sources"]["abuseipdb_key"] is False


def test_a_key_cannot_smuggle_in_headers(client):
    r = client.patch(f"{API}/settings/sources", json={"abuseipdb_key": "abcdefghij\r\nX: 1"})
    assert r.status_code == 422

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from katzenauge.ai.ollama import OllamaProvider
from katzenauge.ai.service import AIService
from katzenauge.app import create_app
from katzenauge.config import Config


class FakeOllama:
    """Answers like Ollama's HTTP API. Used only by tests."""

    def __init__(self) -> None:
        self.running = True
        self.reply = '{"sum": 42}'
        self.requests: list[dict] = []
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
            return httpx.Response(
                200,
                json={
                    "message": {"content": self.reply},
                    "total_duration": 1_500_000_000,
                    "eval_count": 9,
                },
            )
        if path == "/api/ps":
            return httpx.Response(
                200, json={"models": [{"name": "text:8b", "size": 100, "size_vram": 75}]}
            )
        return httpx.Response(404, json={"error": "nope"})


@pytest.fixture
def ollama():
    return FakeOllama()


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path / "data")


@pytest.fixture
def client(config, ollama):
    ai = AIService(False, lambda url: OllamaProvider(url, httpx.MockTransport(ollama)))
    with TestClient(
        create_app(config, ai),
        base_url="http://127.0.0.1:8420",
        headers={"X-Katzenauge": "1"},
        raise_server_exceptions=False,
    ) as c:
        yield c

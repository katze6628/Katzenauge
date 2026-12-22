"""Ollama adapter."""

import asyncio
import base64
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

import httpx

from .base import AIError, ChatResult, ModelInfo, Placement, Role


def is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _is_remote(name: str, *payloads: dict[str, Any]) -> bool:
    """Ollama can list models that really run on its cloud. Those would leak data."""
    tag = name.rpartition(":")[2]
    return (
        tag == "cloud"
        or tag.endswith("-cloud")
        or any(p.get("remote_host") or p.get("remote_model") for p in payloads)
    )


class OllamaProvider:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url
        # trust_env=False keeps private prompts out of any system-wide proxy.
        self._client = httpx.AsyncClient(
            base_url=base_url, transport=transport, trust_env=False, follow_redirects=False
        )
        self._show_cache: dict[str, dict[str, Any]] = {}
        # One graphics card: run one request at a time instead of competing for memory.
        self._inference = asyncio.Lock()

    async def close(self) -> None:
        await self._client.aclose()

    async def _call(self, method: str, path: str, *, json: Any = None, seconds: float = 5) -> dict[str, Any]:
        try:
            response = await self._client.request(method, path, json=json, timeout=seconds)
        except httpx.ConnectError as exc:
            raise AIError("unreachable", f"Nothing answered at {self._base_url}.") from exc
        except httpx.TimeoutException as exc:
            raise AIError("timeout", f"Ollama did not answer within {seconds:g} seconds.") from exc
        except httpx.HTTPError as exc:
            raise AIError("unreachable", "The connection to Ollama was interrupted.") from exc
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.is_success and isinstance(body, dict):
            return body
        reason = body.get("error") if isinstance(body, dict) else None
        if response.status_code == 404 and reason:
            raise AIError("model_missing", str(reason)[:300])
        if reason:
            raise AIError("inference_failed", f"Ollama reported: {str(reason)[:300]}")
        raise AIError("unexpected_reply", f"{self._base_url} did not answer like Ollama does.")

    async def version(self) -> str:
        return str((await self._call("GET", "/api/version")).get("version", "unknown"))

    async def _show(self, name: str, digest: str) -> dict[str, Any]:
        key = f"{name}@{digest}"
        if key not in self._show_cache:
            self._show_cache[key] = await self._call("POST", "/api/show", json={"model": name})
        return self._show_cache[key]

    async def models(self) -> list[ModelInfo]:
        result = []
        for entry in (await self._call("GET", "/api/tags")).get("models") or []:
            name = str(entry["name"])
            try:
                shown = await self._show(name, str(entry.get("digest", "")))
            except AIError as exc:
                if exc.code in {"unreachable", "timeout"}:
                    raise
                shown = {}  # one damaged model must not hide the others
            info = shown.get("model_info") or {}
            context = info.get(f"{info.get('general.architecture')}.context_length")
            details = entry.get("details") or {}
            result.append(
                ModelInfo(
                    name=name,
                    size_bytes=int(entry.get("size") or 0),
                    parameter_size=details.get("parameter_size") or None,
                    quantization=details.get("quantization_level") or None,
                    context_length=context if isinstance(context, int) else None,
                    capabilities=[str(c) for c in shown.get("capabilities") or []],
                    thinks="thinking" in (shown.get("capabilities") or [])
                    or any(v is not False for v in (shown.get("thinking") or {}).get("values") or []),
                    runs_locally=not _is_remote(name, entry, shown),
                )
            )
        return result

    async def chat(
        self,
        model: str,
        messages: list[tuple[Role, str]],
        *,
        schema: dict[str, Any] | None = None,
        temperature: float,
        context_tokens: int,
        timeout_seconds: float,
        max_tokens: int = 1024,
        image: bytes | None = None,
    ) -> ChatResult:
        info = next((m for m in await self.models() if m.name == model), None)
        if info is None:
            raise AIError("model_missing", f"{model} is not installed in Ollama.")
        if not info.runs_locally:
            raise AIError("not_local", f"{model} runs on a remote server, so it is blocked.")
        payload: dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [{"role": role, "content": text} for role, text in messages],
            "options": {
                "temperature": temperature,
                "num_ctx": min(context_tokens, info.context_length or context_tokens),
                # Without a limit, a confused model could write forever.
                "num_predict": max_tokens,
            },
        }
        if image is not None:
            payload["messages"][-1]["images"] = [base64.b64encode(image).decode()]
        if info.thinks:
            # Long hidden reasoning would use up the answer limit. Models that cannot switch it
            # off use their lowest level.
            payload["think"] = False
        if schema is not None:
            payload["format"] = schema
        async with self._inference:
            body = await self._call("POST", "/api/chat", json=payload, seconds=timeout_seconds)
        if body.get("done_reason") == "length":
            raise AIError(
                "cut_off", "The AI ran out of room for its answer. Raise its working memory in Settings."
            )
        return ChatResult(
            text=str((body.get("message") or {}).get("content", "")),
            duration_ms=int(body.get("total_duration") or 0) // 1_000_000,
            output_tokens=body.get("eval_count"),
        )

    async def placement(self, model: str) -> Placement | None:
        for entry in (await self._call("GET", "/api/ps")).get("models") or []:
            size = int(entry.get("size") or 0)
            if model in (entry.get("name"), entry.get("model")) and size:
                fraction = int(entry.get("size_vram") or 0) / size
                return Placement(gpu_fraction=max(0.0, min(1.0, fraction)))
        return None

"""Connects user settings to the AI provider and explains its state in plain words."""

import shutil
from collections.abc import Callable
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from ..settings_store import AISettings
from .base import AIError, ModelInfo, Role
from .ollama import OllamaProvider, is_loopback

State = Literal[
    "ready",
    "not_installed",
    "not_running",
    "no_models",
    "no_model_selected",
    "model_missing",
    "model_blocked",
    "error",
]


class AIStatus(BaseModel):
    state: State
    title: str
    message: str
    version: str | None = None
    active_model: str | None = None
    vision: bool = False
    models: list[ModelInfo] = []


class AITestResult(BaseModel):
    ok: bool
    message: str
    duration_ms: int | None = None
    gpu_fraction: float | None = None


class _Probe(BaseModel):
    sum: int


Reply = TypeVar("Reply", bound=BaseModel)
ProviderFactory = Callable[[str], OllamaProvider]


class AIService:
    def __init__(self, allow_remote: bool, factory: ProviderFactory = OllamaProvider) -> None:
        self._allow_remote = allow_remote
        self._factory = factory
        self._provider: OllamaProvider | None = None
        self._url = ""

    def check_address(self, url: str) -> None:
        if not self._allow_remote and not is_loopback(url):
            raise AIError(
                "not_local",
                "This address is on another computer, so your data would leave this one. "
                "Set KATZENAUGE_ALLOW_REMOTE_OLLAMA=true to allow it.",
            )

    async def provider(self, settings: AISettings) -> OllamaProvider:
        self.check_address(settings.base_url)
        if self._provider is None or self._url != settings.base_url:
            await self.close()
            self._provider, self._url = self._factory(settings.base_url), settings.base_url
        return self._provider

    async def close(self) -> None:
        if self._provider is not None:
            await self._provider.close()
            self._provider = None

    async def status(self, settings: AISettings) -> AIStatus:
        try:
            provider = await self.provider(settings)
            version = await provider.version()
            models = await provider.models()
        except AIError as exc:
            if exc.code != "unreachable":
                return AIStatus(state="error", title="Local AI has a problem", message=exc.message)
            if is_loopback(settings.base_url) and shutil.which("ollama") is None:
                return AIStatus(
                    state="not_installed",
                    title="Ollama was not found",
                    message="Ollama runs the AI on this computer. Install it from ollama.com, "
                    "then check again.",
                )
            return AIStatus(
                state="not_running",
                title="Ollama is not running",
                message=f"{exc.message} Start Ollama, then check again.",
            )

        def result(state: State, title: str, message: str, vision: bool = False) -> AIStatus:
            return AIStatus(
                state=state,
                title=title,
                message=message,
                version=version,
                models=models,
                active_model=settings.model,
                vision=vision,
            )

        if not any(m.runs_locally for m in models):
            return result(
                "no_models",
                "No local AI model is installed",
                "Download a model with “ollama pull” followed by its name, then check again.",
            )
        if settings.model is None:
            return result(
                "no_model_selected",
                "Choose an AI model",
                "Ollama is running. Pick which of your models Katzenauge should use.",
            )
        active = next((m for m in models if m.name == settings.model), None)
        if active is None:
            return result(
                "model_missing",
                "The chosen model is gone",
                f"{settings.model} is no longer installed in Ollama. Choose another model.",
            )
        if not active.runs_locally:
            return result(
                "model_blocked",
                "The chosen model is not local",
                f"{settings.model} runs on a remote server. Choose a model on this computer.",
            )
        vision = settings.vision == "on" or (settings.vision == "auto" and "vision" in active.capabilities)
        return result(
            "ready",
            "Local AI is ready",
            f"{active.name} runs on this computer.",
            vision,
        )

    async def check_model(self, settings: AISettings, name: str) -> None:
        """Refuse a model that is known to run elsewhere."""
        try:
            models = await (await self.provider(settings)).models()
        except AIError as exc:
            if exc.code == "not_local":
                raise
            return  # Ollama is off: the model is checked again before every use
        if any(m.name == name and not m.runs_locally for m in models):
            raise AIError("not_local", f"{name} runs on a remote server. Choose a local model.")

    async def context_size(self, settings: AISettings) -> int:
        """Tokens the chosen model can really consider at once."""
        for model in await (await self.provider(settings)).models():
            if model.name == settings.model and model.context_length:
                return min(model.context_length, settings.context_tokens)
        return settings.context_tokens

    async def ask(
        self,
        settings: AISettings,
        system: str,
        user: str,
        reply: type[Reply],
        max_tokens: int,
        image: bytes | None = None,
    ) -> Reply:
        """Ask for an answer in the form of ``reply``. Tries twice before giving up."""
        if settings.model is None:
            raise AIError("no_model_selected", "Choose an AI model in Settings first.")
        provider = await self.provider(settings)
        messages: list[tuple[Role, str]] = [("system", system), ("user", user)]
        for temperature in (settings.temperature, 0.0):
            result = await provider.chat(
                settings.model,
                messages,
                schema=reply.model_json_schema(),
                temperature=temperature,
                context_tokens=settings.context_tokens,
                timeout_seconds=settings.timeout_seconds,
                max_tokens=max_tokens,
                image=image,
            )
            try:
                return reply.model_validate_json(result.text)
            except ValidationError:
                continue
        raise AIError(
            "bad_format",
            "The AI did not answer in the form Katzenauge needs. A larger model may help.",
        )

    async def test(self, settings: AISettings) -> AITestResult:
        """Run one real request and check that the model follows a required format."""
        if settings.model is None:
            return AITestResult(ok=False, message="Choose a model first.")
        try:
            provider = await self.provider(settings)
            reply = await provider.chat(
                settings.model,
                [("user", "Add 17 and 25. Reply as JSON with the key sum.")],
                schema=_Probe.model_json_schema(),
                temperature=0,
                context_tokens=settings.context_tokens,
                timeout_seconds=settings.timeout_seconds,
            )
        except AIError as exc:
            return AITestResult(ok=False, message=exc.message)
        try:
            placement = await provider.placement(settings.model)
        except AIError:
            placement = None
        gpu = placement.gpu_fraction if placement else None
        try:
            correct = _Probe.model_validate_json(reply.text).sum == 42
            message = (
                "The model answered correctly in the format Katzenauge needs."
                if correct
                else "The model used the right format but got a simple sum wrong. "
                "A larger model will give more dependable results."
            )
            ok = correct
        except ValidationError:
            ok = False
            message = "The model answered, but not in the format Katzenauge needs. Try another one."
        return AITestResult(ok=ok, message=message, duration_ms=reply.duration_ms, gpu_fraction=gpu)

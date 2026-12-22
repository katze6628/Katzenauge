"""What the rest of Katzenauge may ask of a language model, whatever runs it."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel


class AIError(Exception):
    """An AI problem described for the user. ``code`` is stable for programs."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ModelInfo(BaseModel):
    name: str
    size_bytes: int
    parameter_size: str | None = None
    quantization: str | None = None
    context_length: int | None = None
    capabilities: list[str] = []
    runs_locally: bool = True
    #: The model can think before it answers, which can be switched off or reduced.
    thinks: bool = False


class ChatResult(BaseModel):
    text: str
    duration_ms: int
    output_tokens: int | None = None


class Placement(BaseModel):
    """Where a loaded model sits: 1.0 means entirely in graphics memory."""

    gpu_fraction: float


Role = Literal["system", "user", "assistant"]


class AIProvider(Protocol):
    async def version(self) -> str: ...

    async def models(self) -> list[ModelInfo]: ...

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
    ) -> ChatResult: ...

    async def placement(self, model: str) -> Placement | None: ...

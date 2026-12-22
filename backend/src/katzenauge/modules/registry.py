"""Every step that exists. Add a module by adding its ``STEPS`` here."""

from ..identifiers import Identifier
from ..settings_store import SourceSettings
from . import accounts, documents, domains, images, network, web
from .base import Step

STEPS: dict[str, Step] = {
    step.id: step
    for step in [*domains.STEPS, *network.STEPS, *documents.STEPS, *images.STEPS, *web.STEPS, *accounts.STEPS]
}


def has_key(step: Step, keys: SourceSettings) -> bool:
    if step.needs_key == "search":
        return bool(keys.searxng_url or keys.brave_key)
    return step.needs_key is None or bool(getattr(keys, step.needs_key))


def missing(step: Step, keys: SourceSettings, ai: set[str]) -> str | None:
    """What a step lacks to run: "key", "ai" or "vision"."""
    if not has_key(step, keys):
        return "key"
    if step.needs_ai is not None and not ai:
        return "ai"
    if step.needs_ai == "vision" and "vision" not in ai:
        return "vision"
    return None


def steps_for(target: Identifier, scope: str) -> list[Step]:
    return [s for s in STEPS.values() if s.target_type == target.type and (s.quick or scope == "full")]

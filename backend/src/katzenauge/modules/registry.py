"""Every step that exists. Add a module by adding its ``STEPS`` here."""

from ..identifiers import Identifier
from ..settings_store import SourceSettings
from . import domains, network
from .base import Step

STEPS: dict[str, Step] = {step.id: step for step in [*domains.STEPS, *network.STEPS]}


def has_key(step: Step, keys: SourceSettings) -> bool:
    return step.needs_key is None or bool(getattr(keys, step.needs_key))


def steps_for(target: Identifier, scope: str) -> list[Step]:
    return [s for s in STEPS.values() if s.target_type == target.type and (s.quick or scope == "full")]

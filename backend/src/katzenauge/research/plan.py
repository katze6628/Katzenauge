"""Turns starting points into a list of steps, using fixed rules."""

from typing import Literal

from pydantic import BaseModel

from ..identifiers import Identifier, NotUsable, TargetType, parse
from ..models import StoredFile
from ..modules.registry import missing, steps_for
from ..settings_store import SourceSettings

Scope = Literal["quick", "full"]


class PlannedStep(BaseModel):
    step: str
    title: str
    contacts: str
    #: False when a key is missing. Such steps are shown but never run.
    ready: bool
    missing: Literal["key", "ai", "vision"] | None = None


class PlannedGroup(BaseModel):
    target_type: TargetType
    targets: list[str]
    #: True for steps that only run if addresses are discovered along the way.
    follow_up: bool
    steps: list[PlannedStep]


class InputProblem(BaseModel):
    text: str
    message: str


class Plan(BaseModel):
    targets: list[Identifier]
    problems: list[InputProblem]
    groups: list[PlannedGroup]


def read_targets(texts: list[str]) -> tuple[list[Identifier], list[InputProblem]]:
    targets: list[Identifier] = []
    problems = []
    for text in filter(None, (t.strip() for t in texts)):
        try:
            target = parse(text)
        except NotUsable as exc:
            problems.append(InputProblem(text=text, message=str(exc)))
        else:
            if target not in targets:
                targets.append(target)
    return targets, problems


def _group(
    kind: TargetType, targets: list[str], scope: Scope, keys: SourceSettings, follow_up: bool, ai: set[str]
) -> PlannedGroup:
    planned = []
    for step in steps_for(Identifier(type=kind, value=""), scope):
        lack = missing(step, keys, ai)
        planned.append(
            PlannedStep(
                step=step.id,
                title=step.title,
                contacts=step.contacts,
                ready=lack is None,
                missing=lack,
            )
        )
    return PlannedGroup(target_type=kind, targets=targets, follow_up=follow_up, steps=planned)


def make_plan(
    texts: list[str],
    scope: Scope,
    max_depth: int,
    keys: SourceSettings,
    files: list[StoredFile] | None = None,
    ai: set[str] | None = None,
) -> Plan:
    ai = ai or set()
    targets, problems = read_targets(texts)
    targets += [Identifier(type=f.kind, value=f.id) for f in files or []]
    domains = [t.value for t in targets if t.type == "domain"]
    addresses = [t.value for t in targets if t.type == "ip"]
    groups = []
    if domains:
        groups.append(_group("domain", domains, scope, keys, False, ai))
    if addresses:
        groups.append(_group("ip", addresses, scope, keys, False, ai))
    if domains and not addresses and max_depth > 1:
        groups.append(_group("ip", [], scope, keys, True, ai))
    for kind in ("page", "search", "username"):
        values = [t.value for t in targets if t.type == kind]
        if values:
            groups.append(_group(kind, values, scope, keys, False, ai))
    searches = any(t.type == "search" for t in targets)
    if searches and "page" not in {t.type for t in targets} and max_depth > 1:
        groups.append(_group("page", [], scope, keys, True, ai))
    for kind in ("document", "image"):
        names = [f.name for f in files or [] if f.kind == kind]
        if names:
            groups.append(_group(kind, names, scope, keys, False, ai))  # type: ignore[arg-type]
    return Plan(targets=targets, problems=problems, groups=groups)

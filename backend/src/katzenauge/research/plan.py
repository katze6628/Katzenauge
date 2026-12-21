"""Turns starting points into a list of steps, using fixed rules."""

from typing import Literal

from pydantic import BaseModel

from ..identifiers import Identifier, NotUsable, TargetType, parse
from ..modules.registry import has_key, steps_for
from ..settings_store import SourceSettings

Scope = Literal["quick", "full"]


class PlannedStep(BaseModel):
    step: str
    title: str
    contacts: str
    #: False when a key is missing. Such steps are shown but never run.
    ready: bool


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
    kind: TargetType, targets: list[str], scope: Scope, keys: SourceSettings, follow_up: bool
) -> PlannedGroup:
    steps = steps_for(Identifier(type=kind, value=""), scope)
    return PlannedGroup(
        target_type=kind,
        targets=targets,
        follow_up=follow_up,
        steps=[
            PlannedStep(step=s.id, title=s.title, contacts=s.contacts, ready=has_key(s, keys)) for s in steps
        ],
    )


def make_plan(texts: list[str], scope: Scope, max_depth: int, keys: SourceSettings) -> Plan:
    targets, problems = read_targets(texts)
    domains = [t.value for t in targets if t.type == "domain"]
    addresses = [t.value for t in targets if t.type == "ip"]
    groups = []
    if domains:
        groups.append(_group("domain", domains, scope, keys, False))
    if addresses:
        groups.append(_group("ip", addresses, scope, keys, False))
    if domains and not addresses and max_depth > 1:
        groups.append(_group("ip", [], scope, keys, True))
    return Plan(targets=targets, problems=problems, groups=groups)

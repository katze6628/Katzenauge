"""What every research module is made of.

A module contributes ``Step`` objects. A step looks up one target at one source and returns
findings. It never writes to the database and never decides what happens next: the research
engine does both.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from ..identifiers import Identifier, TargetType
from ..net import DnsClient, GuardedClient
from ..settings_store import SourceSettings

Level = Literal["high", "medium", "low"]
EntityType = Literal["domain", "ip", "organization", "network", "country"]


class EntityRef(BaseModel, frozen=True):
    type: EntityType
    value: str = Field(max_length=255)


class RelationRef(BaseModel, frozen=True):
    source: EntityRef
    type: str
    target: EntityRef


class Event(BaseModel):
    """Something that happened on a known day, for the timeline."""

    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    label: str


class Finding(BaseModel):
    topic: Literal["registration", "dns", "certificates", "network", "location", "reputation"]
    statement: str
    #: What this means for someone who has never seen this kind of data.
    meaning: str
    #: ``observed`` was measured directly. ``reported`` is what a source says.
    nature: Literal["observed", "reported", "interpretation", "hypothesis"]
    confidence: Level
    reliability: Level
    source_name: str
    source_url: str | None = None
    method: str
    excerpt: str = Field(max_length=4000)
    entities: list[EntityRef] = []
    relations: list[RelationRef] = []
    events: list[Event] = []


class Result(BaseModel):
    findings: list[Finding] = []
    #: Newly discovered targets the engine may look into, within the user's limits.
    follow_ups: list[Identifier] = []
    #: Shown when there is something to say besides the findings.
    note: str | None = None


@dataclass(frozen=True)
class Context:
    http: GuardedClient
    dns: DnsClient
    keys: SourceSettings


@dataclass(frozen=True)
class Step:
    id: str
    module: str
    target_type: TargetType
    title: str
    #: The service that learns about the target when this step runs.
    contacts: str
    run: Callable[[Context, str], Awaitable[Result]]
    #: Part of the quick scope. Everything belongs to the full scope.
    quick: bool = False
    #: Name of the key in ``SourceSettings`` without which the step cannot run.
    needs_key: str | None = None
    timeout_seconds: float = 60
    #: Reduces a target to what the source is asked about, so that nothing is asked twice.
    aim: Callable[[str], str] = str


def shorten(text: str, limit: int = 4000) -> str:
    return text if len(text) <= limit else f"{text[: limit - 20]}\n[shortened]"

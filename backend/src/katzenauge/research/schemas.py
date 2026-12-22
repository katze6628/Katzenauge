"""An investigation as the interface, the export and the report see it."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict

from ..files.store import FileOut
from ..modules.base import Event
from ..settings_store import ResearchSettings

UTCTime = Annotated[datetime, AfterValidator(lambda t: t.replace(tzinfo=UTC) if t.tzinfo is None else t)]


class FromRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TaskOut(FromRow):
    id: int
    #: The target as people see it, such as a file name.
    label: str
    step: str
    title: str
    contacts: str
    target: str
    depth: int
    status: Literal["pending", "running", "waiting", "done", "failed", "skipped"]
    attempts: int
    message: str | None
    started_at: UTCTime | None
    finished_at: UTCTime | None


class EntityOut(FromRow):
    type: str
    value: str


class EvidenceOut(FromRow):
    id: str
    task_id: int
    topic: str
    statement: str
    meaning: str
    nature: str
    verification: str
    confidence: str
    reliability: str
    source_name: str
    source_url: str | None
    method: str
    excerpt: str
    events: list[Event]
    retrieved_at: UTCTime
    entities: list[EntityOut]


class RelationOut(BaseModel):
    source: EntityOut
    type: str
    target: EntityOut
    evidence: str


class LinkOut(BaseModel):
    kind: Literal["supports", "contradicts", "connects"]
    title: str
    explanation: str
    evidence: list[str]


class ConclusionOut(BaseModel):
    kind: Literal["summary", "interpretation", "hypothesis"]
    origin: Literal["ai", "rule"]
    statement: str
    detail: str
    evidence: list[str]
    confidence: str


class AnalysisOut(BaseModel):
    open_questions: list[str] = []
    #: AI statements that were discarded because the evidence did not back them.
    rejected: int = 0
    left_out: int = 0


class Summary(FromRow):
    id: str
    name: str
    objective: str
    starting_points: list[dict[str, str]]
    status: Literal["running", "pausing", "paused", "completed", "cancelled"]
    note: str | None
    created_at: UTCTime
    finished_at: UTCTime | None
    evidence_count: int
    steps_total: int
    steps_ended: int
    steps_failed: int


class Detail(Summary):
    purpose: Literal["own", "authorized", "organization"] | None = None
    scope: str
    limits: ResearchSettings
    skipped_steps: list[str]
    active_seconds: float
    tasks: list[TaskOut]
    evidence: list[EvidenceOut]
    relations: list[RelationOut]
    files: list[FileOut]
    use_ai: bool
    ai_model: str | None
    links: list[LinkOut]
    conclusions: list[ConclusionOut]
    analysis: AnalysisOut | None

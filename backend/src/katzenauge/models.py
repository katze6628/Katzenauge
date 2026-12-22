"""Tables for investigations and what they find."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, String, Table, Text
from sqlalchemy import UniqueConstraint as Unique
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow

CASCADE = "all, delete-orphan"


class Investigation(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str] = mapped_column(Text)
    starting_points: Mapped[list[dict[str, str]]] = mapped_column(JSON)
    scope: Mapped[str] = mapped_column(String(20))
    skipped_steps: Mapped[list[str]] = mapped_column(JSON)
    limits: Mapped[dict[str, int]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), index=True)
    note: Mapped[str | None] = mapped_column(Text)
    use_ai: Mapped[bool] = mapped_column(default=False)
    #: Why usernames are looked up, as the user stated it: own, authorized or organization.
    purpose: Mapped[str | None] = mapped_column(String(20))
    ai_model: Mapped[str | None] = mapped_column(String(200))
    #: Side notes of the AI analysis, such as open questions.
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    active_seconds: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)

    tasks: Mapped[list["Task"]] = relationship(cascade=CASCADE, order_by="Task.id")
    evidence: Mapped[list["Evidence"]] = relationship(cascade=CASCADE, order_by="Evidence.number")
    entities: Mapped[list["Entity"]] = relationship(cascade=CASCADE, order_by="Entity.id")
    relations: Mapped[list["Relation"]] = relationship(cascade=CASCADE, order_by="Relation.id")
    links: Mapped[list["Link"]] = relationship(cascade=CASCADE, order_by="Link.id")
    conclusions: Mapped[list["Conclusion"]] = relationship(cascade=CASCADE, order_by="Conclusion.id")
    files: Mapped[list["StoredFile"]] = relationship(secondary="investigation_files")


def _owner() -> Mapped[str]:
    return mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)


class Task(Base):
    """One step of the plan. The saved status is also the checkpoint for resuming."""

    __tablename__ = "tasks"
    __table_args__ = (Unique("investigation_id", "step", "target"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[str] = _owner()
    step: Mapped[str] = mapped_column(String(40))
    target_type: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(String(255))
    depth: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(default=0)
    message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


evidence_entities = Table(
    "evidence_entities",
    Base.metadata,
    Column("evidence_id", ForeignKey("evidence.id", ondelete="CASCADE"), primary_key=True),
    Column("entity_id", ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True),
)


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (Unique("investigation_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[str] = _owner()
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    number: Mapped[int]
    topic: Mapped[str] = mapped_column(String(40))
    statement: Mapped[str] = mapped_column(Text)
    meaning: Mapped[str] = mapped_column(Text)
    nature: Mapped[str] = mapped_column(String(20))
    verification: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[str] = mapped_column(String(10))
    reliability: Mapped[str] = mapped_column(String(10))
    source_name: Mapped[str] = mapped_column(String(120))
    source_url: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(120))
    excerpt: Mapped[str] = mapped_column(Text)
    #: Dated events for the timeline: [{"date": "2020-01-02", "label": "..."}]
    events: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    entities: Mapped[list["Entity"]] = relationship(secondary=evidence_entities)


class Entity(Base):
    """A thing that evidence talks about, such as a domain or an organization."""

    __tablename__ = "entities"
    __table_args__ = (Unique("investigation_id", "type", "value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[str] = _owner()
    type: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(255))


class Relation(Base):
    """A direct connection between two entities. It cannot exist without evidence."""

    __tablename__ = "relations"
    __table_args__ = (Unique("evidence_id", "source_id", "target_id", "type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[str] = _owner()
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))
    source_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    target_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(40))


class Link(Base):
    """Two pieces of evidence that support or contradict each other. Found by fixed rules."""

    __tablename__ = "links"

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[str] = _owner()
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    first_id: Mapped[int] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))
    second_id: Mapped[int] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))


class Conclusion(Base):
    """Something concluded from evidence. Kept apart from evidence so the two never mix."""

    __tablename__ = "conclusions"

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[str] = _owner()
    #: summary, interpretation or hypothesis
    kind: Mapped[str] = mapped_column(String(20))
    #: "ai" or "rule"
    origin: Mapped[str] = mapped_column(String(10))
    statement: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
    evidence_numbers: Mapped[list[int]] = mapped_column(JSON)
    confidence: Mapped[str] = mapped_column(String(10))


investigation_files = Table(
    "investigation_files",
    Base.metadata,
    Column("investigation_id", ForeignKey("investigations.id", ondelete="CASCADE"), primary_key=True),
    Column("file_id", ForeignKey("files.id", ondelete="CASCADE"), primary_key=True),
)


class StoredFile(Base):
    """An uploaded file. The content lives on disk under its hash, see files/store.py."""

    __tablename__ = "files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    size: Mapped[int]
    kind: Mapped[str] = mapped_column(String(20))
    format: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

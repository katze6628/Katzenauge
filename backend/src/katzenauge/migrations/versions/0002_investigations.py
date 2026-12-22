"""Investigations, tasks, evidence, entities and relations."""

from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _ref(name: str, target: str, **options: Any) -> sa.Column[Any]:
    kind = sa.String(32) if target == "investigations" else sa.Integer()
    key = sa.ForeignKey(f"{target}.id", ondelete="CASCADE")
    return sa.Column(name, kind, key, nullable=False, **options)


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("starting_points", sa.JSON(), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("skipped_steps", sa.JSON(), nullable=False),
        sa.Column("limits", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("note", sa.Text()),
        sa.Column("active_seconds", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime()),
    )
    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("investigation_id", "investigations", index=True),
        sa.Column("step", sa.String(40), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target", sa.String(255), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text()),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.UniqueConstraint("investigation_id", "step", "target"),
    )
    op.create_table(
        "evidence",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("investigation_id", "investigations", index=True),
        _ref("task_id", "tasks"),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(40), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("meaning", sa.Text(), nullable=False),
        sa.Column("nature", sa.String(20), nullable=False),
        sa.Column("verification", sa.String(20), nullable=False),
        sa.Column("confidence", sa.String(10), nullable=False),
        sa.Column("reliability", sa.String(10), nullable=False),
        sa.Column("source_name", sa.String(120), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("method", sa.String(120), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(), nullable=False, index=True),
        sa.UniqueConstraint("investigation_id", "number"),
    )
    op.create_table(
        "entities",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("investigation_id", "investigations", index=True),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("value", sa.String(255), nullable=False),
        sa.UniqueConstraint("investigation_id", "type", "value"),
    )
    op.create_table(
        "evidence_entities",
        _ref("evidence_id", "evidence", primary_key=True),
        _ref("entity_id", "entities", primary_key=True),
    )
    op.create_table(
        "relations",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("investigation_id", "investigations", index=True),
        _ref("evidence_id", "evidence"),
        _ref("source_id", "entities"),
        _ref("target_id", "entities"),
        sa.Column("type", sa.String(40), nullable=False),
        sa.UniqueConstraint("evidence_id", "source_id", "target_id", "type"),
    )


def downgrade() -> None:
    for table in (
        "relations",
        "evidence_entities",
        "entities",
        "evidence",
        "tasks",
        "investigations",
    ):
        op.drop_table(table)

"""Comparison, conclusions and timeline."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "investigations", sa.Column("use_ai", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("investigations", sa.Column("ai_model", sa.String(200)))
    op.add_column("investigations", sa.Column("analysis", sa.JSON()))
    op.add_column("evidence", sa.Column("events", sa.JSON(), nullable=False, server_default="[]"))
    op.create_table(
        "links",
        sa.Column("id", sa.Integer(), primary_key=True),
        _owner(),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("first_id", sa.Integer(), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "second_id", sa.Integer(), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False
        ),
    )
    op.create_table(
        "conclusions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _owner(),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("origin", sa.String(10), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("evidence_numbers", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(10), nullable=False),
    )


def _owner() -> "sa.Column[str]":
    return sa.Column(
        "investigation_id",
        sa.String(32),
        sa.ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


def downgrade() -> None:
    op.drop_table("conclusions")
    op.drop_table("links")
    with op.batch_alter_table("evidence") as batch:
        batch.drop_column("events")
    with op.batch_alter_table("investigations") as batch:
        for name in ("analysis", "ai_model", "use_ai"):
            batch.drop_column(name)

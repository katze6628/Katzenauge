"""The stated purpose of username research."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("investigations", sa.Column("purpose", sa.String(20)))


def downgrade() -> None:
    with op.batch_alter_table("investigations") as batch:
        batch.drop_column("purpose")

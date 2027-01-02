"""Retain queue receipts while allowing completed jobs to be cleared from history."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None


def upgrade():
    for table in ("jobs", "acquisition_jobs"):
        op.add_column(table, sa.Column("history_cleared", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("jobs", sa.Column("operation", sa.String(20), nullable=False, server_default="mux"))


def downgrade():
    op.drop_column("jobs", "operation")
    for table in ("jobs", "acquisition_jobs"):
        op.drop_column(table, "history_cleared")

"""Prevent simultaneous reservations for an identical output destination."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("uq_active_output", "jobs", ["output_path"], unique=True,
                    sqlite_where=sa.text("state IN ('queued','running')"))


def downgrade():
    op.drop_index("uq_active_output", table_name="jobs")

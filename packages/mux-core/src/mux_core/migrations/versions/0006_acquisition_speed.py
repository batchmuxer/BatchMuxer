"""Persist the latest transfer speed in the acquisition queue."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None


def upgrade():
    op.add_column("acquisition_jobs", sa.Column("bytes_per_second", sa.BigInteger(), nullable=True))


def downgrade():
    op.drop_column("acquisition_jobs", "bytes_per_second")

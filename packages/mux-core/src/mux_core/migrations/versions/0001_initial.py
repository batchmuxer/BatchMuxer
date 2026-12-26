"""Initial durable sessions, templates, approved plans and jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("inspections", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("document", sa.Text(), nullable=False), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_table("templates", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("document", sa.Text(), nullable=False), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_table("plans", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("session_id", sa.String(36), nullable=False),
                    sa.Column("digest", sa.String(64), nullable=False),
                    sa.Column("document", sa.Text(), nullable=False),
                    sa.Column("approval", sa.Text(), nullable=True),
                    sa.Column("created_at", sa.String(40), nullable=False))
    op.create_table("jobs", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.id"), nullable=False),
                    sa.Column("output_job_id", sa.String(36), nullable=False),
                    sa.Column("output_path", sa.Text(), nullable=False),
                    sa.Column("state", sa.String(20), nullable=False),
                    sa.Column("stage", sa.String(40), nullable=False),
                    sa.Column("progress", sa.Integer(), nullable=False),
                    sa.Column("message", sa.Text(), nullable=False),
                    sa.Column("cancel_requested", sa.Boolean(), nullable=False),
                    sa.Column("created_at", sa.String(40), nullable=False),
                    sa.Column("updated_at", sa.String(40), nullable=False),
                    sa.Column("result", sa.Text(), nullable=True),
                    sa.Column("error", sa.Text(), nullable=True),
                    sa.UniqueConstraint("plan_id", "output_job_id", name="uq_plan_output_job"))
    op.create_index("ix_jobs_state_created", "jobs", ["state", "created_at"])
    op.create_index("ix_jobs_plan", "jobs", ["plan_id"])


def downgrade():
    op.drop_table("jobs")
    op.drop_table("plans")
    op.drop_table("templates")
    op.drop_table("inspections")

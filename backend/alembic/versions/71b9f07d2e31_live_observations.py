"""Add provider-scoped live observations without modifying historical tables."""
from alembic import op
import sqlalchemy as sa

revision = "71b9f07d2e31"
down_revision = "50acd152fc20"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("live_sessions",
        sa.Column("source", sa.String(256), primary_key=True),
        sa.Column("session_key", sa.Integer(), primary_key=True),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.CheckConstraint("session_key > 0", name="ck_live_session_key_positive"))
    op.create_table("live_observations",
        sa.Column("record_id", sa.String(64), primary_key=True),
        sa.Column("source", sa.String(256), nullable=False),
        sa.Column("session_key", sa.Integer(), nullable=False),
        sa.Column("driver_number", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(20), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["source", "session_key"], ["live_sessions.source", "live_sessions.session_key"], ondelete="CASCADE"),
        sa.CheckConstraint("driver_number > 0", name="ck_live_driver_positive"),
        sa.CheckConstraint("topic IN ('car_data', 'location')", name="ck_live_topic"))
    op.create_index("ix_live_observations_session_time", "live_observations", ["source", "session_key", "observed_at"])
    op.create_index("ix_live_observations_driver_time", "live_observations", ["source", "session_key", "driver_number", "observed_at"])


def downgrade():
    # Destructive only to the new live tables; export/backup live evidence first.
    op.drop_table("live_observations")
    op.drop_table("live_sessions")

"""Store authorized processed lap traces independently of raw observations."""
from alembic import op
import sqlalchemy as sa

revision = "c92f1a785b60"
down_revision = "b81e6f244d10"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("historical_processed_laps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(100), nullable=False),
        sa.Column("session", sa.String(30), nullable=False),
        sa.Column("provider_session_key", sa.Integer(), nullable=False),
        sa.Column("provider_meeting_key", sa.Integer(), nullable=False),
        sa.Column("provider_circuit_key", sa.Integer(), nullable=False),
        sa.Column("driver_code", sa.String(3), nullable=False),
        sa.Column("driver_number", sa.Integer(), nullable=False),
        sa.Column("lap_number", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("samples", sa.JSON(), nullable=False),
        sa.UniqueConstraint("provider_session_key", "driver_code", "lap_number",
                            name="uq_processed_lap_scope"),
        sa.CheckConstraint("season >= 1950 AND season <= 2100", name="ck_processed_lap_season"),
        sa.CheckConstraint("provider_session_key > 0 AND provider_meeting_key > 0 AND provider_circuit_key > 0",
                           name="ck_processed_lap_provider"),
        sa.CheckConstraint("driver_number >= 1 AND driver_number <= 999 AND lap_number >= 1 AND lap_number <= 150",
                           name="ck_processed_lap_identity"),
    )
    op.create_index("ix_historical_processed_laps_season", "historical_processed_laps", ["season"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM historical_processed_laps")).scalar():
        raise RuntimeError("Export and explicitly remove processed lap traces before downgrade")
    op.drop_index("ix_historical_processed_laps_season", table_name="historical_processed_laps")
    op.drop_table("historical_processed_laps")

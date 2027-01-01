"""Store processed lap/weather sessions separately from raw telemetry."""
from alembic import op
import sqlalchemy as sa

revision = "b81e6f244d10"
down_revision = "8b0cf2311d42"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("historical_weekend_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(100), nullable=False),
        sa.Column("session", sa.String(30), nullable=False),
        sa.Column("lap_sha256", sa.String(64), nullable=False),
        sa.Column("weather_sha256", sa.String(64), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("laps", sa.JSON(), nullable=False),
        sa.Column("weather", sa.JSON(), nullable=False),
        sa.UniqueConstraint("season", "event", "session", name="uq_historical_weekend_scope"),
        sa.CheckConstraint("season >= 1950 AND season <= 2100", name="ck_historical_weekend_season"),
    )


def downgrade():
    # Refuse to silently destroy privately imported data.
    count = op.get_bind().execute(sa.text("SELECT count(*) FROM historical_weekend_sessions")).scalar()
    if count:
        raise RuntimeError("Export and explicitly remove processed session data before downgrade")
    op.drop_table("historical_weekend_sessions")

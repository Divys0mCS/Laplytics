"""Allow missing sectors and store historical telemetry traces."""

from alembic import op
import sqlalchemy as sa

revision = "50acd152fc20"
down_revision = "20fac4daafab"
branch_labels = None
depends_on = None

SECTORS = [f"sector_{number}_time_seconds" for number in (1, 2, 3)]


def upgrade():
    for sector in SECTORS:
        op.alter_column("laps", sector, existing_type=sa.Float(), nullable=True)
    op.create_table(
        "lap_traces",
        sa.Column("lap_id", sa.Integer(), sa.ForeignKey("laps.lap_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("samples", sa.JSON(), nullable=False),
    )


def downgrade():
    for sector in SECTORS:
        op.alter_column("laps", sector, existing_type=sa.Float(), nullable=False)
    op.drop_table("lap_traces")

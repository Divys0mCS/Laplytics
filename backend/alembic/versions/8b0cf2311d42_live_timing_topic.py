"""Allow independently reported timing observations in isolated live storage."""
from alembic import op

revision = "8b0cf2311d42"
down_revision = "71b9f07d2e31"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_live_topic", "live_observations", type_="check")
    op.create_check_constraint("ck_live_topic", "live_observations",
                               "topic IN ('car_data', 'location', 'timing')")


def downgrade():
    # PostgreSQL refuses the narrower check if timing observations exist.
    # No evidence is silently deleted; export/remove it explicitly first.
    op.drop_constraint("ck_live_topic", "live_observations", type_="check")
    op.create_check_constraint("ck_live_topic", "live_observations",
                               "topic IN ('car_data', 'location')")

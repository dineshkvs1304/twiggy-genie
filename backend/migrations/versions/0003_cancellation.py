"""Keep the customer's cancellation reason alongside the cancellation time."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column("orders", sa.Column("cancellation_reason", sa.String(), nullable=True))


def downgrade():
    op.drop_column("orders", "cancellation_reason")

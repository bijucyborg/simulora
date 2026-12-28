"""What the assistant filled in by itself, for each scenario."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scenarios", sa.Column("filled", JSONB))


def downgrade() -> None:
    op.drop_column("scenarios", "filled")

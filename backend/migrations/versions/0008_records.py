"""Raw records: every call behind an answer, and what the solver was given and printed."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("records", JSONB))
    op.add_column("runs", sa.Column("record", JSONB))


def downgrade() -> None:
    op.drop_column("runs", "record")
    op.drop_column("conversations", "records")

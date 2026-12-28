"""What may be read through each connection, uploaded files, and matched data that can be used again."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _wall(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY one_workspace ON {table}
        USING (workspace_id = nullif(current_setting('app.workspace', true), '')::uuid)""")


def _workspace():
    return sa.Column("workspace_id", sa.Uuid, sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)


def _time(name):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.add_column("systems", sa.Column("readable", JSONB))
    op.add_column("conversations", sa.Column("draft", JSONB))
    op.create_table(
        "uploads", sa.Column("system_id", sa.Uuid, sa.ForeignKey("systems.id", ondelete="CASCADE"), primary_key=True),
        _workspace(), sa.Column("content", sa.LargeBinary, nullable=False), _time("created_at"))
    op.create_table(
        "data_sets", sa.Column("id", sa.Uuid, primary_key=True), _workspace(), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("request", JSONB, nullable=False), _time("created_at"), _time("used_at"))
    for table in ("uploads", "data_sets"):
        _wall(table)


def downgrade() -> None:
    op.drop_table("data_sets")
    op.drop_table("uploads")
    op.execute("DELETE FROM systems WHERE kind NOT IN ('odoo', 'rest_workforce', 'rest_tms')")  # unknown to older versions
    op.drop_column("conversations", "draft")
    op.drop_column("systems", "readable")

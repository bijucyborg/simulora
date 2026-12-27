"""Conversations, scenarios and model settings; times with a time zone."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _tenant(**kw):
    return sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False, **kw)


def _created():
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    for column in ("created_at", "finished_at"):
        op.alter_column("runs", column, type_=sa.DateTime(timezone=True),
                        postgresql_using=f"{column} AT TIME ZONE 'UTC'")
    op.create_table(
        "model_settings",
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("choice", postgresql.JSONB, nullable=False),
        sa.Column("secret", sa.LargeBinary))
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid, primary_key=True), _tenant(index=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("turns", sa.Integer, nullable=False),
        sa.Column("history", postgresql.JSONB, nullable=False),
        sa.Column("messages", postgresql.JSONB, nullable=False), _created())
    op.create_table(
        "scenarios",
        sa.Column("id", sa.Uuid, primary_key=True), _tenant(index=True),
        sa.Column("conversation_id", sa.Uuid, sa.ForeignKey("conversations.id"), nullable=False, index=True),
        sa.Column("parent_id", sa.Uuid, sa.ForeignKey("scenarios.id")),
        sa.Column("pack", sa.String(50), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("data", postgresql.JSONB, nullable=False), _created())
    op.add_column("runs", sa.Column("scenario_id", sa.Uuid, sa.ForeignKey("scenarios.id"), index=True))
    op.create_index("ix_runs_scenario_id", "runs", ["scenario_id"], if_not_exists=True)
    op.add_column("runs", sa.Column("base_run_id", sa.Uuid, sa.ForeignKey("runs.id")))
    op.add_column("runs", sa.Column("simulation", postgresql.JSONB))


def downgrade() -> None:
    for column in ("simulation", "base_run_id", "scenario_id"):
        op.drop_column("runs", column)
    for table in ("scenarios", "conversations", "model_settings"):
        op.drop_table(table)

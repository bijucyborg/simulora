"""Workspaces, accounts and roles. Everything that exists moves to "My workspace"."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

MOVED = ("model_settings", "conversations", "systems", "scenarios", "runs")


def _id():
    return sa.Column("id", sa.Uuid, primary_key=True)


def _time(name="created_at", **kw):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, **({"server_default": sa.func.now()} | kw))


def _to(name, target, **kw):
    options = {k: kw.pop(k) for k in ("index", "nullable", "primary_key") if k in kw}
    return sa.Column(name, sa.Uuid, sa.ForeignKey(target, **kw), **({"nullable": False} | options))


def _wall(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY one_workspace ON {table}
        USING (workspace_id = nullif(current_setting('app.workspace', true), '')::uuid)""")


def upgrade() -> None:
    op.add_column("tenants", sa.Column("sso", postgresql.JSONB))
    op.add_column("tenants", sa.Column("sso_secret", sa.LargeBinary))
    op.create_table("workspaces", _id(), _to("tenant_id", "tenants.id", index=True),
                    sa.Column("name", sa.String(100), nullable=False), _time())
    # The first workspace takes the id of its organisation, so existing rows already point to it.
    op.execute("INSERT INTO workspaces (id, tenant_id, name) SELECT id, id, 'My workspace' FROM tenants")
    for table in MOVED:
        op.drop_constraint(f"{table}_tenant_id_fkey", table, type_="foreignkey")
        op.alter_column(table, "tenant_id", new_column_name="workspace_id")
        op.create_foreign_key(f"{table}_workspace_id_fkey", table, "workspaces", ["workspace_id"], ["id"], ondelete="CASCADE")
        if table != "model_settings":
            op.execute(f"ALTER INDEX ix_{table}_tenant_id RENAME TO ix_{table}_workspace_id")
        _wall(table)
    op.create_table(
        "users", _id(), _to("tenant_id", "tenants.id", index=True),
        sa.Column("email", sa.String(254), unique=True), sa.Column("name", sa.String(100), nullable=False),
        sa.Column("password", sa.String), sa.Column("issuer", sa.String), sa.Column("subject", sa.String),
        sa.Column("owner", sa.Boolean, nullable=False), _time(), sa.UniqueConstraint("issuer", "subject"))
    op.create_table(
        "memberships", _to("workspace_id", "workspaces.id", ondelete="CASCADE", primary_key=True),
        _to("user_id", "users.id", ondelete="CASCADE", primary_key=True, index=True),
        sa.Column("role", sa.String(20), nullable=False))
    op.create_table(
        "sign_ins", sa.Column("token", sa.LargeBinary, primary_key=True),
        _to("user_id", "users.id", ondelete="CASCADE", index=True), _time("expires_at", server_default=None))
    op.create_table(
        "links", _id(), sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("token", sa.LargeBinary, nullable=False, unique=True),
        _to("workspace_id", "workspaces.id", ondelete="CASCADE", nullable=True, index=True),
        _to("user_id", "users.id", ondelete="CASCADE", nullable=True),
        _to("created_by", "users.id", ondelete="CASCADE", nullable=True),
        sa.Column("data", postgresql.JSONB, nullable=False), _time("expires_at", server_default=None))
    op.create_table(
        "failed_sign_ins", sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("who", sa.LargeBinary, nullable=False, index=True), _time("at"))
    op.create_table(
        "activity", sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        _to("workspace_id", "workspaces.id", ondelete="CASCADE", index=True),
        sa.Column("who", sa.String(100), nullable=False), sa.Column("what", sa.String(300), nullable=False), _time("at"))
    _wall("activity")


def downgrade() -> None:
    """Only possible while everything is still in the first workspace: other workspaces have no organisation of that id."""
    for table in ("activity", "failed_sign_ins", "links", "sign_ins", "memberships", "users"):
        op.drop_table(table)
    for table in MOVED:
        op.execute(f"DROP POLICY one_workspace ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.drop_constraint(f"{table}_workspace_id_fkey", table, type_="foreignkey")
        op.alter_column(table, "workspace_id", new_column_name="tenant_id")
        op.create_foreign_key(f"{table}_tenant_id_fkey", table, "tenants", ["tenant_id"], ["id"])
        if table != "model_settings":
            op.execute(f"ALTER INDEX ix_{table}_workspace_id RENAME TO ix_{table}_tenant_id")
    op.drop_table("workspaces")
    op.drop_column("tenants", "sso_secret")
    op.drop_column("tenants", "sso")

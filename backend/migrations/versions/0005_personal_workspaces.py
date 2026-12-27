"""A personal workspace for everybody, beside the workspaces of teams."""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("personal_for", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True))
    # The shared one was called "My workspace" by migration 0004, which now sounds like the personal one.
    op.execute("UPDATE workspaces SET name = 'Team workspace' WHERE name = 'My workspace' AND id = tenant_id")
    op.execute("""INSERT INTO workspaces (id, tenant_id, name, personal_for)
        SELECT gen_random_uuid(), tenant_id, 'Personal', id FROM users""")
    op.execute("""INSERT INTO memberships (workspace_id, user_id, role)
        SELECT id, personal_for, 'admin' FROM workspaces WHERE personal_for IS NOT NULL""")


def downgrade() -> None:
    """Deletes the personal workspaces with everything in them."""
    op.execute("DELETE FROM workspaces WHERE personal_for IS NOT NULL")
    op.execute("UPDATE workspaces SET name = 'My workspace' WHERE name = 'Team workspace' AND id = tenant_id")
    op.drop_column("workspaces", "personal_for")

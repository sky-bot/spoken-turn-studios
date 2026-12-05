"""Give existing and new accounts a unique username for login."""

from uuid import uuid4

import sqlalchemy as sa
from alembic import context, op

revision = "0003_add_username_login"
down_revision = "0002_add_account_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("The username migration requires a database connection to preserve existing account names.")
    op.add_column("accounts", sa.Column("username_key", sa.String(240), nullable=False, server_default=""))
    accounts = sa.table(
        "accounts", sa.column("id", sa.Uuid()), sa.column("username", sa.String()), sa.column("username_key", sa.String()),
    )
    connection = op.get_bind()
    rows = connection.execute(sa.select(accounts.c.id, accounts.c.username).order_by(accounts.c.id)).all()
    reserved = {row.username.casefold() for row in rows}
    assigned = set()
    for row in rows:
        username = row.username
        if username.casefold() in assigned:
            # Earlier versions allowed duplicate names. Keep the account ID and assign a unique login name.
            suffix = f"-{row.id.hex}"
            username = row.username[:80 - len(suffix)] + suffix
            while username.casefold() in reserved:
                username = row.username[:47] + "-" + uuid4().hex
            reserved.add(username.casefold())
        key = username.casefold()
        connection.execute(accounts.update().where(accounts.c.id == row.id).values(username=username, username_key=key))
        assigned.add(key)
    op.create_index("uq_accounts_username_key", "accounts", ["username_key"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_accounts_username_key", table_name="accounts")
    op.drop_column("accounts", "username_key")

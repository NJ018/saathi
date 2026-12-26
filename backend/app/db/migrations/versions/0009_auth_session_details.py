"""Sign-in session details: when a session started and was last used, a coarse browser label, and a recent
email-code confirmation for sensitive actions.

Five nullable columns are added to `auth_sessions` and an index on `user_id`, so an account's sessions can be
listed. No existing row is rewritten: sessions that existed before this revision keep working and show their
start and browser as unknown (their last use is filled in the next time they're used). Nothing secret is
added: sessions are still found by the token's hash, which is never shown.

SQLite runs DDL outside the migration's transaction, so an interrupted upgrade can leave some columns added.
Running it again adds only what is missing.

Downgrading drops the index and the five columns. Every session keeps working; the listed details and any
confirmation in progress are lost.

Revision ID: 0009_auth_session_details
Revises: 0008_memory_lane
"""
import sqlalchemy as sa
from alembic import op

revision = "0009_auth_session_details"
down_revision = "0008_memory_lane"
branch_labels = None
depends_on = None

INDEX = ("ix_auth_sessions_user_id", ["user_id"])


def new_columns() -> tuple[sa.Column, ...]:
    """The columns added to `auth_sessions`, built afresh for every use."""
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_label", sa.String(48), nullable=True),
        sa.Column("recent_auth_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recent_auth_purpose", sa.String(24), nullable=True),
    )


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    present = {column["name"] for column in inspector.get_columns("auth_sessions")}
    for column in new_columns():
        if column.name not in present:
            op.add_column("auth_sessions", column)
    if INDEX[0] not in {index["name"] for index in inspector.get_indexes("auth_sessions")}:
        op.create_index(INDEX[0], "auth_sessions", INDEX[1])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if INDEX[0] in {index["name"] for index in inspector.get_indexes("auth_sessions")}:
        op.drop_index(INDEX[0], table_name="auth_sessions")
    present = {column["name"] for column in inspector.get_columns("auth_sessions")}
    # SQLite can't drop columns in place everywhere; batch mode copies the table, keeping its rows and indexes.
    with op.batch_alter_table("auth_sessions") as batch:
        for column in reversed(new_columns()):
            if column.name in present:
                batch.drop_column(column.name)

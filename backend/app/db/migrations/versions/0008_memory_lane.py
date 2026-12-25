"""Memory Lane: version, keep and provenance fields on saved details, and each account's saved-detail fence.

Five columns are added to `saved_memories`, all nullable or with a server default, so no existing row is
rewritten: every detail keeps its ID, text, companion, sharing, saved date and expiry. Existing details get
version 1, `kept` false and a NULL `origin` ("saved from a chat before Memory Lane", the only way in until
now), with no invented source or date. `memory_settings` holds one row per account that has paused saved
details or changed one; nothing is copied into it.

SQLite runs DDL outside the migration's transaction, so an interrupted upgrade can leave some columns
added. Running it again adds only what is missing. A `memory_settings` table that already exists must have
exactly the expected columns, or the upgrade stops rather than accept a half-made schema.

Downgrading drops `memory_settings`, the new index and the five columns. Every saved detail stays, but
which ones the user wrote or kept, their versions and their edit times are lost.

Revision ID: 0008_memory_lane
Revises: 0007_mood_checkins
"""
import sqlalchemy as sa
from alembic import op

revision = "0008_memory_lane"
down_revision = "0007_mood_checkins"
branch_labels = None
depends_on = None

INDEX = ("ix_saved_memories_user_persona_created", ["user_id", "persona", "created_at"])


def new_columns() -> tuple[sa.Column, ...]:
    """The columns added to `saved_memories`, built afresh for every use."""
    return (
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("kept", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("origin", sa.String(16), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
    )


def settings_table() -> tuple:
    return (
        sa.Column("user_id", sa.String(80), primary_key=True),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("generation", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def check_settings(inspector) -> None:
    expected = {column.name for column in settings_table()}
    found = {column["name"] for column in inspector.get_columns("memory_settings")}
    if found != expected:
        raise RuntimeError(f"Table memory_settings exists but doesn't match (missing columns {sorted(expected - found)}, "
                           f"unexpected {sorted(found - expected)}). Restore a backup or remove the partial table before upgrading.")


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    present = {column["name"] for column in inspector.get_columns("saved_memories")}
    for column in new_columns():
        if column.name not in present:
            op.add_column("saved_memories", column)
    if INDEX[0] not in {index["name"] for index in inspector.get_indexes("saved_memories")}:
        op.create_index(INDEX[0], "saved_memories", INDEX[1])
    if "memory_settings" in set(inspector.get_table_names()):
        check_settings(inspector)
    else:
        op.create_table("memory_settings", *settings_table())


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "memory_settings" in set(inspector.get_table_names()):
        op.drop_table("memory_settings")
    if INDEX[0] in {index["name"] for index in inspector.get_indexes("saved_memories")}:
        op.drop_index(INDEX[0], table_name="saved_memories")
    present = {column["name"] for column in inspector.get_columns("saved_memories")}
    # SQLite can't drop columns in place everywhere; batch mode copies the table, keeping its rows and indexes.
    with op.batch_alter_table("saved_memories") as batch:
        for column in reversed(new_columns()):
            if column.name in present:
                batch.drop_column(column.name)

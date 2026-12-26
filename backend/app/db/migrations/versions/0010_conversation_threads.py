"""Conversation threads: the registry that fences remembered conversations and records their deletion.

One new table, `conversation_threads`, with one row per remembered conversation. Nothing existing changes:
checkpoint tables belong to LangGraph and keep their rows and thread IDs, and generation 1's checkpoint ID
is the thread ID conversations already use. Rows for existing conversations are added at startup by
app.services.conversations.adopt, which reads the checkpoint store (a separate SQLite file in development,
so it can't be done here). Adoption only inserts rows; it never deletes a checkpoint.

SQLite runs DDL outside the migration's transaction, so an interrupted upgrade can leave the table without
its indexes. Running it again adds only what is missing. A table that already exists must have exactly the
expected columns and named constraints, or the upgrade stops rather than accept a half-made schema.

Downgrading is refused while a deleted conversation still has checkpoints waiting to be purged, or while a
conversation has been restarted (generation 2 or later): the previous version doesn't know about
generations, so it would read deleted context or lose track of the newer one. Otherwise it drops the table.

Revision ID: 0010_conversation_threads
Revises: 0009_auth_session_details
"""
import sqlalchemy as sa
from alembic import op

revision = "0010_conversation_threads"
down_revision = "0009_auth_session_details"
branch_labels = None
depends_on = None

TABLE = "conversation_threads"
UNPURGED = "purged_generation < deleted_generation"


def columns() -> tuple:
    return (
        sa.Column("thread_key", sa.String(320), primary_key=True),
        sa.Column("user_id", sa.String(80), nullable=False),
        sa.Column("history_key", sa.String(32), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("deleted_generation", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("purged_generation", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("generation >= 1 AND purged_generation >= 0 AND purged_generation <= deleted_generation "
                           "AND deleted_generation <= generation", name="ck_conversation_threads_generations"),
    )


def check_table(inspector) -> None:
    """A table made earlier (by an interrupted upgrade, or straight from the models in development) must have
    exactly these columns and its named constraints. Missing indexes are added by the upgrade."""
    items = columns()
    expected = {item.name for item in items if isinstance(item, sa.Column)}
    found = {column["name"] for column in inspector.get_columns(TABLE)}
    problems = []
    if found != expected:
        problems.append(f"missing columns {sorted(expected - found)}, unexpected {sorted(found - expected)}")
    uniques = {item.name for item in items if isinstance(item, sa.UniqueConstraint)}
    if missing := sorted(uniques - {unique["name"] for unique in inspector.get_unique_constraints(TABLE)}):
        problems.append(f"missing unique constraints {missing}")
    checks = {item.name for item in items if isinstance(item, sa.CheckConstraint)}
    if missing := sorted(checks - {check["name"] for check in inspector.get_check_constraints(TABLE)}):
        problems.append(f"missing check constraints {missing}")
    if problems:
        raise RuntimeError(f"Table {TABLE} exists but doesn't match ({'; '.join(problems)}). "
                           "Restore a backup or remove the partial table before upgrading.")


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if TABLE in set(inspector.get_table_names()):
        check_table(inspector)
    else:
        op.create_table(TABLE, *columns())
    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(TABLE)}
    if "ix_conversation_threads_user_id" not in indexes:
        op.create_index("ix_conversation_threads_user_id", TABLE, ["user_id"])
    if "ix_conversation_threads_unpurged" not in indexes:
        op.create_index("ix_conversation_threads_unpurged", TABLE, ["updated_at"],
                        sqlite_where=sa.text(UNPURGED), postgresql_where=sa.text(UNPURGED))


def begin_before_dropping(bind) -> None:
    """SQLite's driver starts a transaction only before a data change, so a DROP that comes first commits on
    its own. When this revision and the one before it are downgraded together and the earlier one refuses,
    the version change rolls back but the drop wouldn't, leaving the schema behind its recorded revision.
    Starting the transaction first lets the drop roll back with it."""
    if bind.dialect.name == "sqlite":
        bind.execute(sa.text("UPDATE alembic_version SET version_num = version_num"))


def downgrade() -> None:
    bind = op.get_bind()
    if TABLE not in set(sa.inspect(bind).get_table_names()):
        return
    blocking = bind.execute(sa.text(f"SELECT count(*) FROM {TABLE} WHERE {UNPURGED} OR generation > 1")).scalar()
    if blocking:
        raise RuntimeError(f"{blocking} conversation(s) have deleted context still to purge or were restarted. "
                           "Let the deletion worker finish purging, or keep this revision.")
    begin_before_dropping(bind)
    op.drop_table(TABLE)

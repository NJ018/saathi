"""Account deletions: the durable record and fence for deleting an account.

One new table, `account_deletions`, with one row per account being or recently deleted. Nothing existing
changes and nothing is backfilled. While a row exists the account can't sign in and nothing may write for it
(app.db.fence). A row holds the account ID, the deletion's ID, its progress and lease, an error code and a
SHA-256 of the browser's status token: no email, content or token.

SQLite runs DDL outside the migration's transaction, so an interrupted upgrade can leave the table without
its indexes. Running it again adds only what is missing. A table that already exists must have exactly the
expected columns and named constraints, or the upgrade stops.

Downgrading is refused while any row exists: dropping the table would lift the fence on accounts being
deleted, and forget the completed deletions a restored backup must be reconciled against.

Revision ID: 0011_account_deletions
Revises: 0010_conversation_threads
"""
import sqlalchemy as sa
from alembic import op

revision = "0011_account_deletions"
down_revision = "0010_conversation_threads"
branch_labels = None
depends_on = None

TABLE = "account_deletions"


def columns() -> tuple:
    return (
        sa.Column("user_id", sa.String(80), primary_key=True),
        sa.Column("deletion_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("stage", sa.String(16), nullable=False, server_default="accept"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_error", sa.String(48), nullable=True),
        sa.Column("provider_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("status_token_hash", sa.String(64), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claim_id", sa.String(36), nullable=True),
        sa.Column("claimed_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'completed', 'quarantined')", name="ck_account_deletions_status"),
        sa.CheckConstraint("stage IN ('accept', 'erase', 'checkpoints', 'verify', 'provider', 'confirm', 'record', 'done')",
                           name="ck_account_deletions_stage"),
        sa.CheckConstraint("provider_status IN ('pending', 'deleted', 'absent', 'not_applicable')",
                           name="ck_account_deletions_provider"),
        sa.CheckConstraint("(status = 'completed') = (completed_at IS NOT NULL)", name="ck_account_deletions_completed"),
        sa.CheckConstraint("attempts >= 0", name="ck_account_deletions_attempts"),
        sa.UniqueConstraint("deletion_id", name="uq_account_deletions_deletion_id"),
        sa.UniqueConstraint("status_token_hash", name="uq_account_deletions_status_token"),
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
    if "ix_account_deletions_due" not in indexes:
        op.create_index("ix_account_deletions_due", TABLE, ["next_run_at"],
                        sqlite_where=sa.text("status = 'pending'"), postgresql_where=sa.text("status = 'pending'"))
    if "ix_account_deletions_completed" not in indexes:
        op.create_index("ix_account_deletions_completed", TABLE, ["completed_at"],
                        sqlite_where=sa.text("status = 'completed'"), postgresql_where=sa.text("status = 'completed'"))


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
    rows = bind.execute(sa.text(f"SELECT count(*) FROM {TABLE}")).scalar()
    if rows:
        raise RuntimeError(f"{rows} account deletion record(s) exist. Downgrading would lift their fence; keep this revision.")
    begin_before_dropping(bind)
    op.drop_table(TABLE)

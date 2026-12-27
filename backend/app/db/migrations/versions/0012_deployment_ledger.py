"""Deployment ledger: the database's binding to its account-deletion ledger, and the ledger watermark.

One new table, `deployment_ledger`, with at most one row (`id = 1`). Nothing existing changes and nothing is
backfilled. `python -m app.accounts ledger init` (or `bind`, or `adopt`) writes the row; from then on the
backend refuses to start, and stops serving, unless that ledger is present, intact and not behind the
`head_seq`/`head_hash` the database last recorded, whatever the environment says (docs/DEPLOYMENT.md).

SQLite runs DDL outside the migration's transaction, so an interrupted upgrade can be run again. A table that
already exists must have exactly the expected columns and named constraints, or the upgrade stops.

Downgrading is refused while the row exists: dropping it would remove the protection against a missing or
older ledger. 0011's downgrade still refuses while any deletion record exists.

Revision ID: 0012_deployment_ledger
Revises: 0011_account_deletions
"""
import sqlalchemy as sa
from alembic import op

revision = "0012_deployment_ledger"
down_revision = "0011_account_deletions"
branch_labels = None
depends_on = None

TABLE = "deployment_ledger"


def columns() -> tuple:
    return (
        sa.Column("id", sa.SmallInteger(), primary_key=True, autoincrement=False),
        sa.Column("deployment_id", sa.String(64), nullable=False),
        sa.Column("ledger_id", sa.String(36), nullable=False),
        sa.Column("ledger_path", sa.String(1024), nullable=False),
        sa.Column("requires_mount", sa.Boolean(), nullable=False),
        sa.Column("head_seq", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("head_hash", sa.String(64), nullable=False),
        sa.Column("bound_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_deployment_ledger_singleton"),
        sa.CheckConstraint("length(deployment_id) > 0", name="ck_deployment_ledger_deployment"),
        sa.CheckConstraint("head_seq >= 0", name="ck_deployment_ledger_head"),
    )


def check_table(inspector) -> None:
    """A table made earlier (by an interrupted upgrade, or straight from the models in development) must have
    exactly these columns and its named constraints."""
    items = columns()
    expected = {item.name for item in items if isinstance(item, sa.Column)}
    found = {column["name"] for column in inspector.get_columns(TABLE)}
    problems = []
    if found != expected:
        problems.append(f"missing columns {sorted(expected - found)}, unexpected {sorted(found - expected)}")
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


def begin_before_dropping(bind) -> None:
    """SQLite's driver starts a transaction only before a data change, so a DROP that comes first commits on
    its own. Starting the transaction first lets the drop roll back with a refused downgrade further down."""
    if bind.dialect.name == "sqlite":
        bind.execute(sa.text("UPDATE alembic_version SET version_num = version_num"))


def downgrade() -> None:
    bind = op.get_bind()
    if TABLE not in set(sa.inspect(bind).get_table_names()):
        return
    if bind.execute(sa.text(f"SELECT count(*) FROM {TABLE}")).scalar():
        raise RuntimeError("This database is bound to a deletion ledger. Downgrading would remove that protection; "
                           "keep this revision.")
    begin_before_dropping(bind)
    op.drop_table(TABLE)

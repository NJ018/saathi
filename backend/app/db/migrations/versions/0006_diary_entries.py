"""Add My Diary's cloud journal: entries and each account's journal settings.

Additive only: no existing table changes. Neither table has a foreign key; ownership is the account ID,
as for game matches and Relax Together. Nothing is copied into these tables by the upgrade: diary entries
live on users' devices until a user turns the cloud journal on and chooses entries to save there. A table
that already exists must have exactly the expected columns and unique constraints, or the upgrade stops
rather than accept a half-made schema; an index it lacks is created.

Downgrading drops these two tables, and with them every cloud journal entry, deletion marker and
setting. It deletes nothing else, and entries kept on devices are untouched.

Revision ID: 0006_diary_entries
Revises: 0005_relax_sessions
"""
import sqlalchemy as sa
from alembic import op

revision = "0006_diary_entries"
down_revision = "0005_relax_sessions"
branch_labels = None
depends_on = None

TABLES = ("diary_entries", "diary_settings")


def timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def definitions() -> dict[str, tuple]:
    """Each table's columns and constraints, built afresh for every use."""
    return {
        "diary_entries": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(80), nullable=False),
            sa.Column("client_id", sa.String(64), nullable=False),
            sa.Column("title", sa.String(120), nullable=True),
            sa.Column("body", sa.Text(), nullable=True),
            sa.Column("journal_date", sa.Date(), nullable=True),
            sa.Column("mood", sa.String(32), nullable=True),
            sa.Column("tags", sa.JSON(), nullable=True),
            sa.Column("content_bytes", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("version", sa.Integer(), nullable=False),
            timestamp("created_at"),
            timestamp("updated_at"),
            timestamp("deleted_at", nullable=True),
            sa.UniqueConstraint("user_id", "client_id", name="uq_diary_entries_client"),
        ),
        "diary_settings": (
            sa.Column("user_id", sa.String(80), primary_key=True),
            sa.Column("sync_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("generation", sa.Integer(), nullable=False, server_default=sa.text("1")),
            sa.Column("entry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("content_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
            timestamp("consented_at", nullable=True),
            timestamp("created_at"),
            timestamp("updated_at"),
        ),
    }


INDEXES = {
    "diary_entries": (("ix_diary_entries_user_listing", ["user_id", "deleted_at", "journal_date", "created_at", "id"]),
                      ("ix_diary_entries_deleted_at", ["deleted_at"])),
}


def check_existing(inspector, table: str, items: tuple) -> None:
    """A table made earlier (by an interrupted upgrade, since SQLite DDL isn't transactional, or straight
    from the models in development) must have exactly these columns and its unique constraints. Missing
    indexes are only an optimisation and are added by the upgrade."""
    expected = {item.name for item in items if isinstance(item, sa.Column)}
    found = {column["name"] for column in inspector.get_columns(table)}
    problems = []
    if found != expected:
        problems.append(f"missing columns {sorted(expected - found)}, unexpected {sorted(found - expected)}")
    uniques = {item.name for item in items if isinstance(item, sa.UniqueConstraint)}
    if missing := sorted(uniques - {unique["name"] for unique in inspector.get_unique_constraints(table)}):
        problems.append(f"missing unique constraints {missing}")
    if problems:
        raise RuntimeError(f"Table {table} exists but doesn't match ({'; '.join(problems)}). "
                           "Restore a backup or remove the partial My Diary tables before upgrading.")


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names())
    for table, items in definitions().items():
        indexes = set()
        if table in existing:
            check_existing(inspector, table, items)
            indexes = {index["name"] for index in inspector.get_indexes(table)}
        else:
            op.create_table(table, *items)
        for name, columns in INDEXES.get(table, ()):
            if name not in indexes:
                op.create_index(name, table, columns)


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)

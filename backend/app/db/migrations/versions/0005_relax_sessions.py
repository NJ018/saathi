"""Add the Relax Together tables: activity sessions and generated bedtime stories.

Additive only: no existing table changes. Neither table has a foreign key. Ownership is the account ID,
as for game matches, and a session refers to a generated story by ID in its settings, so deleting or
expiring a story leaves the session's record in place. A table that already exists must have exactly
the expected columns and unique constraints, or the upgrade stops rather than accept a half-made schema;
an index it lacks is created.

Downgrading drops these two tables, and with them every Relax Together session record and generated
story. It deletes nothing else.

Revision ID: 0005_relax_sessions
Revises: 0004_group_chats
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_relax_sessions"
down_revision = "0004_group_chats"
branch_labels = None
depends_on = None

TABLES = ("relax_sessions", "relax_stories")


def timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def definitions() -> dict[str, tuple]:
    """Each table's columns and constraints, built afresh for every use."""
    return {
        "relax_sessions": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(80), nullable=False),
            sa.Column("activity", sa.String(16), nullable=False),
            sa.Column("environment", sa.String(24), nullable=False),
            sa.Column("companion", sa.String(32), nullable=True),
            sa.Column("language", sa.String(16), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("finished", sa.String(16), nullable=True),
            sa.Column("config", sa.JSON(), nullable=False),
            sa.Column("state", sa.JSON(), nullable=False),
            sa.Column("phase_ms", sa.BigInteger(), nullable=True),
            sa.Column("elapsed_ms", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
            timestamp("running_since", nullable=True),
            sa.Column("open_slot", sa.SmallInteger(), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("request_id", sa.String(64), nullable=True),
            timestamp("started_at", nullable=True),
            timestamp("completed_at", nullable=True),
            timestamp("created_at"),
            timestamp("updated_at"),
            sa.UniqueConstraint("user_id", "request_id", name="uq_relax_sessions_request"),
            sa.UniqueConstraint("user_id", "open_slot", name="uq_relax_sessions_open"),
        ),
        "relax_stories": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(80), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("language", sa.String(16), nullable=False),
            sa.Column("theme", sa.String(24), nullable=False),
            sa.Column("ages", sa.String(16), nullable=False),
            sa.Column("title", sa.String(120), nullable=True),
            sa.Column("paragraphs", sa.JSON(), nullable=True),
            sa.Column("request_id", sa.String(64), nullable=False),
            timestamp("created_at"),
            timestamp("expires_at"),
            sa.UniqueConstraint("user_id", "request_id", name="uq_relax_stories_request"),
        ),
    }


INDEXES = {
    "relax_sessions": (("ix_relax_sessions_user_status_updated", ["user_id", "status", "updated_at"]),),
    "relax_stories": (("ix_relax_stories_user_status_created", ["user_id", "status", "created_at"]),
                      ("ix_relax_stories_expires_at", ["expires_at"])),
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
                           "Restore a backup or remove the partial Relax Together tables before upgrading.")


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

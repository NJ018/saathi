"""Add Mood Insights' cloud mood history: check-ins and each account's mood history settings.

Additive only: no existing table changes. Neither table has a foreign key; ownership is the account ID,
as for My Diary. Nothing is copied into these tables by the upgrade: check-ins live on users' devices
until a user turns the cloud mood history on and chooses check-ins to save there. A table that already
exists must have exactly the expected columns, unique constraint and intensity check, or the upgrade stops
rather than accept a half-made schema; an index it lacks is created.

`uq_mood_checkins_home_day` is a partial unique index: one live Home check-in (made on Home, or imported
from Home's old storage) per account and day. Detailed check-ins and deletion markers aren't limited.

Downgrading drops these two tables, and with them every cloud check-in, deletion marker and setting. It
deletes nothing else, and check-ins kept on devices are untouched.

Revision ID: 0007_mood_checkins
Revises: 0006_diary_entries
"""
import sqlalchemy as sa
from alembic import op

revision = "0007_mood_checkins"
down_revision = "0006_diary_entries"
branch_labels = None
depends_on = None

TABLES = ("mood_checkins", "mood_settings")
QUICK_DAY = "source IN ('home', 'legacy-home') AND deleted_at IS NULL"
INTENSITY = "intensity IS NULL OR (intensity >= 1 AND intensity <= 5)"


def timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def definitions() -> dict[str, tuple]:
    """Each table's columns and constraints, built afresh for every use."""
    return {
        "mood_checkins": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(80), nullable=False),
            sa.Column("client_id", sa.String(64), nullable=False),
            sa.Column("mood", sa.String(32), nullable=True),
            sa.Column("intensity", sa.SmallInteger(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("note_bytes", sa.Integer(), nullable=False, server_default=sa.text("0")),
            timestamp("recorded_at", nullable=True),
            sa.Column("local_date", sa.Date(), nullable=True),
            sa.Column("time_zone", sa.String(64), nullable=True),
            sa.Column("source", sa.String(16), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False),
            timestamp("created_at"),
            timestamp("updated_at"),
            timestamp("deleted_at", nullable=True),
            sa.UniqueConstraint("user_id", "client_id", name="uq_mood_checkins_client"),
            sa.CheckConstraint(INTENSITY, name="ck_mood_checkins_intensity"),
        ),
        "mood_settings": (
            sa.Column("user_id", sa.String(80), primary_key=True),
            sa.Column("sync_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("generation", sa.Integer(), nullable=False, server_default=sa.text("1")),
            sa.Column("checkin_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("note_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
            timestamp("consented_at", nullable=True),
            timestamp("created_at"),
            timestamp("updated_at"),
        ),
    }


# (name, columns, unique, partial condition)
INDEXES = {
    "mood_checkins": (("ix_mood_checkins_user_listing", ["user_id", "deleted_at", "local_date", "recorded_at", "id"], False, None),
                      ("ix_mood_checkins_deleted_at", ["deleted_at"], False, None),
                      ("uq_mood_checkins_home_day", ["user_id", "local_date"], True, QUICK_DAY)),
}


def check_existing(inspector, table: str, items: tuple) -> None:
    """A table made earlier (by an interrupted upgrade, since SQLite DDL isn't transactional, or straight
    from the models in development) must have exactly these columns, its unique constraint and its check.
    Missing indexes are added by the upgrade."""
    expected = {item.name for item in items if isinstance(item, sa.Column)}
    found = {column["name"] for column in inspector.get_columns(table)}
    problems = []
    if found != expected:
        problems.append(f"missing columns {sorted(expected - found)}, unexpected {sorted(found - expected)}")
    uniques = {item.name for item in items if isinstance(item, sa.UniqueConstraint)}
    if missing := sorted(uniques - {unique["name"] for unique in inspector.get_unique_constraints(table)}):
        problems.append(f"missing unique constraints {missing}")
    checks = {item.name for item in items if isinstance(item, sa.CheckConstraint)}
    if missing := sorted(checks - {check["name"] for check in inspector.get_check_constraints(table)}):
        problems.append(f"missing check constraints {missing}")
    if problems:
        raise RuntimeError(f"Table {table} exists but doesn't match ({'; '.join(problems)}). "
                           "Restore a backup or remove the partial Mood Insights tables before upgrading.")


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
        for name, columns, unique, where in INDEXES.get(table, ()):
            if name not in indexes:
                partial = {"sqlite_where": sa.text(where), "postgresql_where": sa.text(where)} if where else {}
                op.create_index(name, table, columns, unique=unique, **partial)


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)

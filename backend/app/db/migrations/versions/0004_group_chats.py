"""Add the Group Chats tables: groups, members, messages, images and saved group details.

Additive only: no existing table changes, and private saved details (`saved_memories`) are untouched.
Child tables cascade from `chat_groups` (enforced by PostgreSQL; the application also deletes children
itself, because SQLite enforces foreign keys only when asked to). A table that already exists must have
exactly the expected columns, unique constraints and link to `chat_groups`, or the upgrade stops rather
than accept a half-made schema; an index it lacks is created.

Downgrading drops these five tables, and with them every group conversation, member list, picture and
saved group detail. It deletes nothing else.

Revision ID: 0004_group_chats
Revises: 0003_game_matches
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_group_chats"
down_revision = "0003_game_matches"
branch_labels = None
depends_on = None

TABLES = ("chat_groups", "chat_group_members", "chat_group_messages", "chat_group_images", "chat_group_memories")


def timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def counter(name: str, start: int = 0) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False, server_default=sa.text(str(start)))


def group_key(primary: bool = False) -> sa.Column:
    return sa.Column("group_id", sa.String(36), sa.ForeignKey("chat_groups.id", ondelete="CASCADE"),
                     nullable=False, primary_key=primary)


def definitions() -> dict[str, tuple]:
    """Each table's columns and constraints, built afresh for every use."""
    return {
        "chat_groups": (
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(80), nullable=False),
            sa.Column("template", sa.String(16), nullable=True),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("name", sa.String(48), nullable=False),
            sa.Column("description", sa.String(160), nullable=False, server_default=""),
            sa.Column("icon", sa.String(16), nullable=False),
            sa.Column("tone", sa.String(16), nullable=False),
            sa.Column("settings", sa.JSON(), nullable=False),
            counter("revision", 1), counter("epoch", 1), counter("last_seq"), counter("read_seq"), counter("pruned_seq"),
            sa.Column("active_turn", sa.String(64), nullable=True),
            sa.Column("active_attempt", sa.String(36), nullable=True),
            timestamp("active_until", nullable=True),
            sa.Column("request_id", sa.String(64), nullable=True),
            timestamp("last_message_at", nullable=True), timestamp("created_at"), timestamp("updated_at"),
            sa.UniqueConstraint("user_id", "template", name="uq_chat_groups_template"),
            sa.UniqueConstraint("user_id", "request_id", name="uq_chat_groups_request"),
        ),
        "chat_group_members": (
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            group_key(),
            sa.Column("companion", sa.String(32), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            counter("context_from_seq"),
            timestamp("joined_at"),
            sa.UniqueConstraint("group_id", "companion", name="uq_chat_group_members_companion"),
        ),
        "chat_group_messages": (
            sa.Column("id", sa.String(36), primary_key=True),
            group_key(),
            sa.Column("epoch", sa.Integer(), nullable=False),
            sa.Column("seq", sa.Integer(), nullable=False),
            sa.Column("sender", sa.String(16), nullable=False),
            sa.Column("companion", sa.String(32), nullable=True),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("mentions", sa.JSON(), nullable=True),
            sa.Column("turn_id", sa.String(64), nullable=True),
            sa.Column("reply_to", sa.String(36), sa.ForeignKey("chat_group_messages.id", ondelete="CASCADE"),
                      nullable=True),
            sa.Column("status", sa.String(16), nullable=True),
            sa.Column("attempt", sa.String(36), nullable=True),
            sa.Column("failure", sa.String(32), nullable=True),
            sa.Column("crisis", sa.Boolean(), nullable=False, server_default=sa.false()),
            timestamp("created_at"),
            sa.UniqueConstraint("group_id", "seq", name="uq_chat_group_messages_seq"),
            sa.UniqueConstraint("group_id", "turn_id", name="uq_chat_group_messages_turn"),
        ),
        "chat_group_images": (
            group_key(primary=True),
            sa.Column("media_type", sa.String(16), nullable=False),
            sa.Column("width", sa.Integer(), nullable=False),
            sa.Column("height", sa.Integer(), nullable=False),
            sa.Column("size", sa.Integer(), nullable=False),
            sa.Column("digest", sa.String(64), nullable=False),
            sa.Column("data", sa.LargeBinary(), nullable=False),
            timestamp("created_at"),
        ),
        "chat_group_memories": (
            sa.Column("id", sa.String(36), primary_key=True),
            group_key(),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("content", sa.String(200), nullable=False),
            sa.Column("source_seq", sa.Integer(), nullable=False),
            timestamp("created_at"),
            timestamp("expires_at"),
        ),
    }


INDEXES = {
    "chat_groups": (("ix_chat_groups_user_status_activity", ["user_id", "status", "last_message_at"]),),
    "chat_group_messages": (("ix_chat_group_messages_reply_to", ["reply_to"]),),
    "chat_group_memories": (("ix_chat_group_memories_group_created", ["group_id", "created_at"]),
                            ("ix_chat_group_memories_expires_at", ["expires_at"])),
}


def check_existing(inspector, table: str, items: tuple) -> None:
    """A table made earlier (by an interrupted upgrade, since SQLite DDL isn't transactional, or straight
    from the models in development) must have exactly these columns, its unique constraints and its link
    to `chat_groups`. Missing indexes are only an optimisation and are added by the upgrade."""
    expected = {item.name for item in items if isinstance(item, sa.Column)}
    found = {column["name"] for column in inspector.get_columns(table)}
    problems = []
    if found != expected:
        problems.append(f"missing columns {sorted(expected - found)}, unexpected {sorted(found - expected)}")
    uniques = {item.name for item in items if isinstance(item, sa.UniqueConstraint)}
    if missing := sorted(uniques - {unique["name"] for unique in inspector.get_unique_constraints(table)}):
        problems.append(f"missing unique constraints {missing}")
    if "group_id" in expected and not any(key["referred_table"] == "chat_groups" and key["constrained_columns"] == ["group_id"]
                                          for key in inspector.get_foreign_keys(table)):
        problems.append("no foreign key from group_id to chat_groups")
    if problems:
        raise RuntimeError(f"Table {table} exists but doesn't match ({'; '.join(problems)}). "
                           "Restore a backup or remove the partial Group Chats tables before upgrading.")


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

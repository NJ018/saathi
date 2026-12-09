"""Add game_matches, game_participants and game_moves for saved games.

Additive only: no existing table changes. The tables hold game positions, seats
and moves (cell numbers), never chat text. Downgrading drops only these three
tables and their match history.

Revision ID: 0003_game_matches
Revises: 0002_provider_usage_daily
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_game_matches"
down_revision = "0002_provider_usage_daily"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Like 0002: a development database created straight from the models may already have them.
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "game_matches" not in existing:
        create_matches()
    if "game_participants" not in existing:
        create_participants()
    if "game_moves" not in existing:
        create_moves()


def create_matches() -> None:
    op.create_table(
        "game_matches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(80), nullable=False),
        sa.Column("game", sa.String(32), nullable=False),
        sa.Column("difficulty", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(8), nullable=True),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("commentary", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("previous_match_id", sa.String(36), nullable=True),
        sa.Column("chat_turns", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "request_id", name="uq_game_matches_request"),
    )
    op.create_index("ix_game_matches_user_status_updated", "game_matches", ["user_id", "status", "updated_at"])


def create_participants() -> None:
    op.create_table(
        "game_participants",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.String(36), nullable=False),
        sa.Column("seat", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("companion", sa.String(32), nullable=True),
        sa.Column("marker", sa.String(16), nullable=False),
        sa.UniqueConstraint("match_id", "seat", name="uq_game_participants_seat"),
    )


def create_moves() -> None:
    op.create_table(
        "game_moves",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.String(36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("seat", sa.Integer(), nullable=False),
        sa.Column("action", sa.JSON(), nullable=False),
        sa.Column("action_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_id", "seq", name="uq_game_moves_seq"),
        sa.UniqueConstraint("match_id", "action_id", name="uq_game_moves_action"),
    )


def downgrade() -> None:
    op.drop_table("game_moves")
    op.drop_table("game_participants")
    op.drop_index("ix_game_matches_user_status_updated", table_name="game_matches")
    op.drop_table("game_matches")

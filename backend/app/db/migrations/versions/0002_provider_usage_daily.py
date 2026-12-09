"""Add provider_usage_daily for persistent daily Groq and ElevenLabs budgets.

Holds quantities only (turns, tokens, voice notes, TTS characters), never content.
Downgrading drops only this table and its usage counters.

Revision ID: 0002_provider_usage_daily
Revises: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_provider_usage_daily"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

TABLE = "provider_usage_daily"


def upgrade() -> None:
    # A development database created from the models before Alembic may already have it.
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(80), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("metric", sa.String(48), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "usage_date", "provider", "metric", name="uq_provider_usage_daily_scope"),
    )
    op.create_index("ix_provider_usage_daily_date_metric", TABLE, ["usage_date", "provider", "metric"])


def downgrade() -> None:
    op.drop_index("ix_provider_usage_daily_date_metric", table_name=TABLE)
    op.drop_table(TABLE)

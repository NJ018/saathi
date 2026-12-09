"""Baseline: users, auth_sessions, usage_events and saved_memories.

Creates the tables on an empty database. On a database written by the earlier
startup DDL, renames `usuage_events`, adds the nullable profile columns and the
saved-detail sharing flag when missing, and leaves every row in place.

Revision ID: 0001_baseline
Revises:
"""
from alembic import op

from app.db.baseline import upgrade_to_baseline

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    upgrade_to_baseline(op.get_bind())


def downgrade() -> None:
    raise RuntimeError(
        "Refusing to downgrade below the baseline: it would drop user profiles, sessions, "
        "usage events and saved details. Restore a backup instead."
    )

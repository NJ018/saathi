from datetime import date, datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, Index, Integer, String, UniqueConstraint, false, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow()->datetime:
  return datetime.now(timezone.utc)

class Base(DeclarativeBase):
  pass

class User(Base):
  __tablename__="users"
  
  id: Mapped[str]=mapped_column(String,primary_key=True)
  name: Mapped[str]=mapped_column(String,default="")
  is_adult:Mapped[bool]=mapped_column(Boolean,default=False)
  created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
  age: Mapped[int | None] = mapped_column(Integer)
  gender: Mapped[str | None] = mapped_column(String(16))
  preferred_language: Mapped[str | None] = mapped_column(String(16))
  hindi_address: Mapped[str | None] = mapped_column(String(16))


class AuthSession(Base):
  __tablename__ = "auth_sessions"

  token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  email: Mapped[str] = mapped_column(String(254))
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
  

class UsageEvent(Base):
  """One row per message. Used to spot heavy or late-night use per persona."""
  
  __tablename__="usage_events"
  
  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[str] = mapped_column(String, index=True)
  persona: Mapped[str] = mapped_column(String)
  message_chars: Mapped[int] = mapped_column(Integer, default=0)
  crisis: Mapped[bool] = mapped_column(Boolean, default=False)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SavedMemory(Base):
  __tablename__ = "saved_memories"

  id: Mapped[str] = mapped_column(String, primary_key=True)
  user_id: Mapped[str] = mapped_column(String, index=True)
  persona: Mapped[str] = mapped_column(String, index=True)
  kind: Mapped[str] = mapped_column(String)
  content: Mapped[str] = mapped_column(String(200))
  is_shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ProviderUsage(Base):
  """Daily provider usage counts per account. Holds quantities only, never content.

  user_id "*" holds the total across all accounts for global budgets.
  """

  __tablename__ = "provider_usage_daily"
  __table_args__ = (
    UniqueConstraint("user_id", "usage_date", "provider", "metric", name="uq_provider_usage_daily_scope"),
    Index("ix_provider_usage_daily_date_metric", "usage_date", "provider", "metric"),
  )

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[str] = mapped_column(String(80))
  usage_date: Mapped[date] = mapped_column(Date)
  provider: Mapped[str] = mapped_column(String(32))
  metric: Mapped[str] = mapped_column(String(48))
  quantity: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GameMatch(Base):
  """One game between the account's user and companions. Rules live in app.games.

  `state` is the engine's position and `commentary` the companion's recent reaction
  lines; neither holds user-written text. `version` is the optimistic lock: every
  change increments it, and an update from a stale version changes nothing.
  """

  __tablename__ = "game_matches"
  __table_args__ = (
    UniqueConstraint("user_id", "request_id", name="uq_game_matches_request"),
    Index("ix_game_matches_user_status_updated", "user_id", "status", "updated_at"),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  game: Mapped[str] = mapped_column(String(32))
  difficulty: Mapped[str] = mapped_column(String(16))
  status: Mapped[str] = mapped_column(String(16))
  outcome: Mapped[str | None] = mapped_column(String(8))
  state: Mapped[dict] = mapped_column(JSON)
  commentary: Mapped[dict] = mapped_column(JSON)
  version: Mapped[int] = mapped_column(Integer)
  request_id: Mapped[str | None] = mapped_column(String(64))
  previous_match_id: Mapped[str | None] = mapped_column(String(36))
  chat_turns: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

  __mapper_args__ = {"version_id_col": version}


class GameParticipant(Base):
  """A seat in a match: the user (kind "human") or a companion (character key)."""

  __tablename__ = "game_participants"
  __table_args__ = (UniqueConstraint("match_id", "seat", name="uq_game_participants_seat"),)

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  match_id: Mapped[str] = mapped_column(String(36))
  seat: Mapped[int] = mapped_column(Integer)
  kind: Mapped[str] = mapped_column(String(16))
  companion: Mapped[str | None] = mapped_column(String(32))
  marker: Mapped[str] = mapped_column(String(16))


class GameMove(Base):
  """One accepted move. `action_id` is the client's idempotency key for the user's moves."""

  __tablename__ = "game_moves"
  __table_args__ = (
    UniqueConstraint("match_id", "seq", name="uq_game_moves_seq"),
    UniqueConstraint("match_id", "action_id", name="uq_game_moves_action"),
  )

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  match_id: Mapped[str] = mapped_column(String(36))
  seq: Mapped[int] = mapped_column(Integer)
  seat: Mapped[int] = mapped_column(Integer)
  action: Mapped[dict] = mapped_column(JSON)
  action_id: Mapped[str | None] = mapped_column(String(64))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

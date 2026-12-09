from datetime import date, datetime, timezone

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Index, Integer, String, UniqueConstraint, false, text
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

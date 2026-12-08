from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, false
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


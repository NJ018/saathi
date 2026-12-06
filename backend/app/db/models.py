from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String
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
  

class UsuageEvent(Base):
  """One row per message. Used to spot heavy or nate light use per persona."""
  
  __tablename__="usuage_events"
  
  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[str] = mapped_column(String, index=True)
  persona: Mapped[str] = mapped_column(String)
  message_chars: Mapped[int] = mapped_column(Integer, default=0)
  crisis: Mapped[bool] = mapped_column(Boolean, default=False)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


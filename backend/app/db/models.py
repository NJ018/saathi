from datetime import date, datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, LargeBinary,
                        SmallInteger, String, Text, UniqueConstraint, false, text)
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
  user_id: Mapped[str] = mapped_column(String(80), index=True)
  email: Mapped[str] = mapped_column(String(254))
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
  # Shown in Settings › Account (0009). Unknown (NULL) for sessions from before it; `last_seen_at` is updated
  # at most hourly, and `client_label` is a coarse "Browser on System", never the raw User-Agent.
  created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  client_label: Mapped[str | None] = mapped_column(String(48))
  # A recent email-code confirmation on this session, for one purpose (app.services.sessions).
  recent_auth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  recent_auth_purpose: Mapped[str | None] = mapped_column(String(24))
  

class UsageEvent(Base):
  """One row per message: companion, length and time, kept `USAGE_RETENTION_DAYS`. Meant for spotting heavy or
  late-night use per persona; nothing reads it yet. `crisis` is no longer recorded and is cleared at startup."""
  
  __tablename__="usage_events"
  
  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[str] = mapped_column(String, index=True)
  persona: Mapped[str] = mapped_column(String)
  message_chars: Mapped[int] = mapped_column(Integer, default=0)
  crisis: Mapped[bool] = mapped_column(Boolean, default=False)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SavedMemory(Base):
  """A saved detail a companion may use in later chats (docs/MEMORY_LANE.md).

  `kept` marks a detail the user wrote or chose to keep: it has its own limits and is never deleted to make
  room for a captured one. `origin` is "chat" or "manual", or NULL for details saved from chats before
  0008, which had no other way in. `version` goes up with every change; `edited_at` is set only when the
  user changed the text or category, so an edited detail is never shown as their exact words.
  """

  __tablename__ = "saved_memories"
  __table_args__ = (Index("ix_saved_memories_user_persona_created", "user_id", "persona", "created_at"),)

  id: Mapped[str] = mapped_column(String, primary_key=True)
  user_id: Mapped[str] = mapped_column(String, index=True)
  persona: Mapped[str] = mapped_column(String, index=True)
  kind: Mapped[str] = mapped_column(String)
  content: Mapped[str] = mapped_column(String(200))
  is_shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
  version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
  kept: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  origin: Mapped[str | None] = mapped_column(String(16))
  updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MemorySetting(Base):
  """One account's saved-detail fence. Made the first time it's needed.

  `paused` switches saved details off on every device; resuming turns nothing on. `generation` goes up with
  every change the user makes (delete, edit, share, keep, pause, resume), and a chat turn saves what it
  captured only if the generation it started with is still current and the account isn't paused.
  """

  __tablename__ = "memory_settings"

  user_id: Mapped[str] = mapped_column(String(80), primary_key=True)
  paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  generation: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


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


class ChatGroup(Base):
  """A Group Chats room owned by one account (docs/GROUP_CHATS.md).

  `epoch` goes up each time the conversation is cleared, and `last_seq` hands out message numbers that
  never go back, even after a clear. `revision` is the lock for edits from the client. A generation holds
  the lease (`active_turn`, `active_attempt`, `active_until`), and only that attempt, before the lease ends
  and in the same epoch, may save replies. A deleted preset room stays as a marker with no content
  (`status` "deleted") so that it isn't created again.
  """

  __tablename__ = "chat_groups"
  __table_args__ = (
    UniqueConstraint("user_id", "template", name="uq_chat_groups_template"),
    UniqueConstraint("user_id", "request_id", name="uq_chat_groups_request"),
    Index("ix_chat_groups_user_status_activity", "user_id", "status", "last_message_at"),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  template: Mapped[str | None] = mapped_column(String(16))
  status: Mapped[str] = mapped_column(String(16))
  name: Mapped[str] = mapped_column(String(48))
  description: Mapped[str] = mapped_column(String(160), default="", server_default="")
  icon: Mapped[str] = mapped_column(String(16))
  tone: Mapped[str] = mapped_column(String(16))
  settings: Mapped[dict] = mapped_column(JSON)
  revision: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
  epoch: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
  last_seq: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  read_seq: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  pruned_seq: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  active_turn: Mapped[str | None] = mapped_column(String(64))
  active_attempt: Mapped[str | None] = mapped_column(String(36))
  active_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  request_id: Mapped[str | None] = mapped_column(String(64))
  last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatGroupMember(Base):
  """A companion in a group. It may see the conversation from `context_from_seq` on (0: all of it)."""

  __tablename__ = "chat_group_members"
  __table_args__ = (UniqueConstraint("group_id", "companion", name="uq_chat_group_members_companion"),)

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  group_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_groups.id", ondelete="CASCADE"))
  companion: Mapped[str] = mapped_column(String(32))
  position: Mapped[int] = mapped_column(Integer)
  context_from_seq: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatGroupMessage(Base):
  """One message in a group. A user message is also the durable record of its turn: `turn_id` (the
  client's), `status` (pending, answered or failed), the generation `attempt` answering it and a failure
  code. Companion and safety messages point to it through `reply_to`."""

  __tablename__ = "chat_group_messages"
  __table_args__ = (
    UniqueConstraint("group_id", "seq", name="uq_chat_group_messages_seq"),
    UniqueConstraint("group_id", "turn_id", name="uq_chat_group_messages_turn"),
    Index("ix_chat_group_messages_reply_to", "reply_to"),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  group_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_groups.id", ondelete="CASCADE"))
  epoch: Mapped[int] = mapped_column(Integer)
  seq: Mapped[int] = mapped_column(Integer)
  sender: Mapped[str] = mapped_column(String(16))        # user | companion | safety
  companion: Mapped[str | None] = mapped_column(String(32))
  text: Mapped[str] = mapped_column(Text)
  mentions: Mapped[dict | None] = mapped_column(JSON)
  turn_id: Mapped[str | None] = mapped_column(String(64))
  reply_to: Mapped[str | None] = mapped_column(String(36), ForeignKey("chat_group_messages.id", ondelete="CASCADE"))
  status: Mapped[str | None] = mapped_column(String(16))
  attempt: Mapped[str | None] = mapped_column(String(36))
  failure: Mapped[str | None] = mapped_column(String(32))
  crisis: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatGroupImage(Base):
  """A group's own picture, decoded, resized and re-encoded without metadata before it is stored."""

  __tablename__ = "chat_group_images"

  group_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_groups.id", ondelete="CASCADE"), primary_key=True)
  media_type: Mapped[str] = mapped_column(String(16))
  width: Mapped[int] = mapped_column(Integer)
  height: Mapped[int] = mapped_column(Integer)
  size: Mapped[int] = mapped_column(Integer)
  digest: Mapped[str] = mapped_column(String(64))
  data: Mapped[bytes] = mapped_column(LargeBinary)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatGroupMemory(Base):
  """A detail the user said in a group that has saving turned on: an exact quote, never shared with
  private chats or other groups. `source_seq` is the message it came from, so a companion that joined
  later never sees details from before its join."""

  __tablename__ = "chat_group_memories"
  __table_args__ = (Index("ix_chat_group_memories_group_created", "group_id", "created_at"),)

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  group_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_groups.id", ondelete="CASCADE"))
  kind: Mapped[str] = mapped_column(String(16))
  content: Mapped[str] = mapped_column(String(200))
  source_seq: Mapped[int] = mapped_column(Integer)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class RelaxSession(Base):
  """One Relax Together activity, from setup to its end. Timing comes from the server's clock.

  The current timed phase is `phase_ms` long (None when the activity has no timer). It had run
  `elapsed_ms` before `running_since`, which is set only while it runs. `state` holds the activity's
  progress (a Study Together round, a story bookmark) and never anything the user wrote. `open_slot` is 1
  while the session is unfinished and None afterwards, so the unique (user_id, open_slot) allows one
  unfinished session per account. `version` is the optimistic lock, as in GameMatch.
  """

  __tablename__ = "relax_sessions"
  __table_args__ = (
    UniqueConstraint("user_id", "request_id", name="uq_relax_sessions_request"),
    UniqueConstraint("user_id", "open_slot", name="uq_relax_sessions_open"),
    Index("ix_relax_sessions_user_status_updated", "user_id", "status", "updated_at"),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  activity: Mapped[str] = mapped_column(String(16))
  environment: Mapped[str] = mapped_column(String(24))
  companion: Mapped[str | None] = mapped_column(String(32))
  language: Mapped[str] = mapped_column(String(16))
  status: Mapped[str] = mapped_column(String(16))
  finished: Mapped[str | None] = mapped_column(String(16))
  config: Mapped[dict] = mapped_column(JSON)
  state: Mapped[dict] = mapped_column(JSON)
  phase_ms: Mapped[int | None] = mapped_column(BigInteger)
  elapsed_ms: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
  running_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  open_slot: Mapped[int | None] = mapped_column(SmallInteger)
  version: Mapped[int] = mapped_column(Integer)
  request_id: Mapped[str | None] = mapped_column(String(64))
  started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

  __mapper_args__ = {"version_id_col": version}


class RelaxStory(Base):
  """A bedtime story written by the model on request, kept for 30 days.

  A row starts `pending` when generation begins, so a repeated request with the same `request_id` never
  calls the model again. Only an `accepted` story, which passed the local checks and the safety review,
  has a title and paragraphs, and only one that hasn't reached `expires_at` is ever shown or narrated.
  A `rejected` story keeps no text at all.
  """

  __tablename__ = "relax_stories"
  __table_args__ = (
    UniqueConstraint("user_id", "request_id", name="uq_relax_stories_request"),
    Index("ix_relax_stories_user_status_created", "user_id", "status", "created_at"),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  status: Mapped[str] = mapped_column(String(16))
  language: Mapped[str] = mapped_column(String(16))
  theme: Mapped[str] = mapped_column(String(24))
  ages: Mapped[str] = mapped_column(String(16))
  title: Mapped[str | None] = mapped_column(String(120))
  paragraphs: Mapped[list | None] = mapped_column(JSON)
  request_id: Mapped[str] = mapped_column(String(64))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class DiaryEntry(Base):
  """A cloud journal entry, kept only for an account that turned the cloud journal on and chose to save it.

  `client_id` is the entry's ID on the device that wrote it, so importing the same entry twice finds it.
  `content_bytes` is what this entry counts towards the account's limit (UTF-8 bytes of title, body and
  tags). A deleted entry stays for a while as a marker: `deleted_at` is set and every field that held
  writing is cleared, so a device that was away can learn the entry was deleted instead of saving it again.
  `version` goes up with every change; a change made from an older version is a conflict.
  """

  __tablename__ = "diary_entries"
  __table_args__ = (
    UniqueConstraint("user_id", "client_id", name="uq_diary_entries_client"),
    Index("ix_diary_entries_user_listing", "user_id", "deleted_at", "journal_date", "created_at", "id"),
    Index("ix_diary_entries_deleted_at", "deleted_at"),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  client_id: Mapped[str] = mapped_column(String(64))
  title: Mapped[str | None] = mapped_column(String(120))
  body: Mapped[str | None] = mapped_column(Text)
  journal_date: Mapped[date | None] = mapped_column(Date)
  mood: Mapped[str | None] = mapped_column(String(32))
  tags: Mapped[list | None] = mapped_column(JSON)
  content_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  version: Mapped[int] = mapped_column(Integer)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DiarySetting(Base):
  """One account's cloud journal switch, its sync generation, and running totals for the limits.

  `generation` goes up when the journal is turned off, when every cloud entry is deleted, and when old
  deletion markers are removed. Every write names the generation it was made in, so a device that
  hasn't heard about one of those changes can't write until it has refreshed. `entry_count` and
  `content_bytes` count live entries; they change in the same statement that checks the limits, so two
  requests at once can't both get past them.
  """

  __tablename__ = "diary_settings"

  user_id: Mapped[str] = mapped_column(String(80), primary_key=True)
  sync_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  generation: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
  entry_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  content_bytes: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
  consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# Home's quick check-in: at most one live one per account and day, counting an imported legacy one.
QUICK_DAY = "source IN ('home', 'legacy-home') AND deleted_at IS NULL"


class MoodCheckin(Base):
  """A cloud mood check-in, kept only for an account that turned the cloud mood history on and chose to
  save it (docs/MOOD_INSIGHTS.md).

  `client_id` is the check-in's ID on the device that made it, so saving it twice finds it. `local_date`
  is the date where it was made, fixed then and never worked out again. `recorded_at` and `time_zone`
  are null for a check-in imported from Home's old one-value storage. `note_bytes` is what the note counts
  towards the account's limit (its UTF-8 bytes). A deleted check-in stays for a while as a marker:
  `deleted_at` is set and the mood, intensity, note, date, time and source are cleared, so a device that
  was away learns it was deleted instead of saving it again. `version` goes up with every change.
  """

  __tablename__ = "mood_checkins"
  __table_args__ = (
    UniqueConstraint("user_id", "client_id", name="uq_mood_checkins_client"),
    CheckConstraint("intensity IS NULL OR (intensity >= 1 AND intensity <= 5)", name="ck_mood_checkins_intensity"),
    Index("ix_mood_checkins_user_listing", "user_id", "deleted_at", "local_date", "recorded_at", "id"),
    Index("ix_mood_checkins_deleted_at", "deleted_at"),
    Index("uq_mood_checkins_home_day", "user_id", "local_date", unique=True,
          sqlite_where=text(QUICK_DAY), postgresql_where=text(QUICK_DAY)),
  )

  id: Mapped[str] = mapped_column(String(36), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  client_id: Mapped[str] = mapped_column(String(64))
  mood: Mapped[str | None] = mapped_column(String(32))
  intensity: Mapped[int | None] = mapped_column(SmallInteger)
  note: Mapped[str | None] = mapped_column(Text)
  note_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  local_date: Mapped[date | None] = mapped_column(Date)
  time_zone: Mapped[str | None] = mapped_column(String(64))
  source: Mapped[str | None] = mapped_column(String(16))
  version: Mapped[int] = mapped_column(Integer)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MoodSetting(Base):
  """One account's cloud mood history switch, its sync generation, and running totals for the limits.

  Separate from the cloud journal's: consenting to one doesn't turn on the other. `generation` goes up when
  the history is turned off, when every cloud check-in is deleted, and when old deletion markers are
  removed; every write names the generation it was made in. `checkin_count` and `note_bytes` count live
  check-ins and change in the same statement that checks the limits.
  """

  __tablename__ = "mood_settings"

  user_id: Mapped[str] = mapped_column(String(80), primary_key=True)
  sync_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
  generation: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
  checkin_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  note_bytes: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
  consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ConversationThread(Base):
  """One remembered conversation's place in the checkpoint store (0010, docs/SETTINGS_PRIVACY.md#conversation-generations).

  `thread_key` is the thread ID conversations have always had, `<account>:<history key>[:<conversation>]`, and
  generation 1's checkpoint ID. A deleted conversation keeps its row: `deleted_generation` says which
  generations are gone, so no request can write to them again, and `purged_generation` says which have been
  verified empty in the checkpoint store. Only an explicit restart starts generation `deleted_generation + 1`,
  under its own checkpoint ID (app.services.conversations).
  """

  __tablename__ = "conversation_threads"
  __table_args__ = (
    CheckConstraint("generation >= 1 AND purged_generation >= 0 AND purged_generation <= deleted_generation "
                    "AND deleted_generation <= generation", name="ck_conversation_threads_generations"),
    Index("ix_conversation_threads_user_id", "user_id"),
    Index("ix_conversation_threads_unpurged", "updated_at",
          sqlite_where=text("purged_generation < deleted_generation"),
          postgresql_where=text("purged_generation < deleted_generation")),
  )

  thread_key: Mapped[str] = mapped_column(String(320), primary_key=True)
  user_id: Mapped[str] = mapped_column(String(80))
  history_key: Mapped[str] = mapped_column(String(32))
  generation: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
  deleted_generation: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  purged_generation: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountDeletion(Base):
  """A deletion the account asked for, and the fence that keeps it deleted (0011, docs/SETTINGS_PRIVACY.md#account-deletion-as-built).

  While a row exists, nothing may write for the account (app.db.fence) and it can't sign in. `stage` is the
  next step the worker owes it; `claim_id` and `claimed_until` are the lease of the worker running it. No
  email, content or token is kept: `status_token_hash` is the SHA-256 of a random token only the browser has.
  `quarantined` rows come from reconciling a restored database whose deletion can't be proved either way.
  """

  __tablename__ = "account_deletions"
  __table_args__ = (
    CheckConstraint("status IN ('pending', 'completed', 'quarantined')", name="ck_account_deletions_status"),
    CheckConstraint("stage IN ('accept', 'erase', 'checkpoints', 'verify', 'provider', 'confirm', 'record', 'done')",
                    name="ck_account_deletions_stage"),
    CheckConstraint("provider_status IN ('pending', 'deleted', 'absent', 'not_applicable')",
                    name="ck_account_deletions_provider"),
    CheckConstraint("(status = 'completed') = (completed_at IS NOT NULL)", name="ck_account_deletions_completed"),
    CheckConstraint("attempts >= 0", name="ck_account_deletions_attempts"),
    UniqueConstraint("deletion_id", name="uq_account_deletions_deletion_id"),
    UniqueConstraint("status_token_hash", name="uq_account_deletions_status_token"),
    Index("ix_account_deletions_due", "next_run_at",
          sqlite_where=text("status = 'pending'"), postgresql_where=text("status = 'pending'")),
    Index("ix_account_deletions_completed", "completed_at",
          sqlite_where=text("status = 'completed'"), postgresql_where=text("status = 'completed'")),
  )

  user_id: Mapped[str] = mapped_column(String(80), primary_key=True)
  deletion_id: Mapped[str] = mapped_column(String(36))
  status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
  stage: Mapped[str] = mapped_column(String(16), default="accept", server_default="accept")
  attempts: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
  last_error: Mapped[str | None] = mapped_column(String(48))
  provider_status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
  status_token_hash: Mapped[str] = mapped_column(String(64))
  requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
  next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
  completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
  claim_id: Mapped[str | None] = mapped_column(String(36))
  claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeploymentLedger(Base):
  """The one deletion ledger this database belongs to, and the last point of it the database has recorded
  (0012, docs/DEPLOYMENT.md#migration-0012).

  Written only by `python -m app.accounts ledger init|bind|adopt`. While the row exists the backend won't start,
  and stops serving, unless that ledger is present, intact and not behind `head_seq`/`head_hash`, whatever the
  environment says. The watermark only moves forward, by a conditional update on the previous value
  (app.services.ledger_guard). No account data is kept here.
  """

  __tablename__ = "deployment_ledger"
  __table_args__ = (
    CheckConstraint("id = 1", name="ck_deployment_ledger_singleton"),
    CheckConstraint("length(deployment_id) > 0", name="ck_deployment_ledger_deployment"),
    CheckConstraint("head_seq >= 0", name="ck_deployment_ledger_head"),
  )

  id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
  deployment_id: Mapped[str] = mapped_column(String(64))
  ledger_id: Mapped[str] = mapped_column(String(36))
  ledger_path: Mapped[str] = mapped_column(String(1024))
  requires_mount: Mapped[bool] = mapped_column(Boolean)
  head_seq: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
  head_hash: Mapped[str] = mapped_column(String(64))
  bound_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
  updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

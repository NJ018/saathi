"""Request and response bodies for /games."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings
from app.schemas.chat import HISTORY_ITEMS, TURN_ID_PATTERN, HistoryTurn

REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"
GAME_KEY_PATTERN = r"^[a-z0-9-]{1,32}$"
FirstPlayer = Literal["human", "companion", "random"]
Actor = Literal["human", "companion"]
Status = Literal["active", "paused", "completed", "abandoned"]
Outcome = Literal["win", "loss", "draw"]


class GameRequest(BaseModel):
    """Request bodies name only the intended action. Extra fields such as a board,
    winner or score are refused (422) rather than silently ignored."""

    model_config = ConfigDict(extra="forbid")


class LevelOut(BaseModel):
    key: str
    label: str
    description: str


class GameOut(BaseModel):
    key: str
    name: str
    player_counts: list[int]
    levels: list[LevelOut]
    default_level: str
    first_player: list[FirstPlayer]


class MatchCreate(GameRequest):
    game: str = Field(pattern=GAME_KEY_PATTERN)
    companion: str = Field(min_length=1, max_length=64)
    difficulty: str = Field(min_length=1, max_length=16)
    first: FirstPlayer = "human"
    # Client-generated. Repeating a request with the same id returns the match it created.
    request_id: str = Field(pattern=REQUEST_ID_PATTERN)


class TicTacToeAction(GameRequest):
    cell: int = Field(ge=0, le=8, strict=True)


class MoveIn(GameRequest):
    action: TicTacToeAction
    # The match version the client saw. A stale version is refused with the latest match.
    version: int = Field(ge=1)
    # Client-generated. Retrying a move with the same id never plays it twice.
    action_id: str = Field(pattern=REQUEST_ID_PATTERN)


class VersionIn(GameRequest):
    version: int = Field(ge=1)


class RestartIn(GameRequest):
    request_id: str = Field(pattern=REQUEST_ID_PATTERN)
    # Who starts the new match. "alternate" (the default) lets the other seat start.
    first: FirstPlayer | Literal["alternate"] = "alternate"
    difficulty: str | None = Field(default=None, min_length=1, max_length=16)


class ParticipantOut(BaseModel):
    seat: int
    kind: Actor
    companion: str | None
    marker: str


class MoveOut(BaseModel):
    seq: int
    actor: Actor
    action: dict[str, Any]    # Tic-Tac-Toe: {"cell": 0-8}
    created_at: datetime


class ReactionOut(BaseModel):
    event: str
    text: str
    language: str
    version: int


class ChatAllowance(BaseModel):
    enabled: bool
    remaining: int


class MatchOut(BaseModel):
    id: str
    game: str
    companion: str
    companion_style: str
    difficulty: str
    status: Status
    version: int
    participants: list[ParticipantOut]
    # The engine's public view. Tic-Tac-Toe: {"board": [9 × "X" | "O" | null]}, row by row.
    position: dict[str, Any]
    turn: Actor | None
    # The user's legal moves now (empty unless it is the user's turn in an active match).
    legal_moves: list[Any]
    outcome: Outcome | None
    winner: Actor | None
    winning_cells: list[int] | None
    moves: list[MoveOut]
    reaction: ReactionOut | None
    chat: ChatAllowance
    previous_match_id: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    # True when this response repeats a request that was already applied.
    replayed: bool = False


class MatchSummary(BaseModel):
    id: str
    game: str
    companion: str
    difficulty: str
    status: Status
    outcome: Outcome | None
    position: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class RecordCounts(BaseModel):
    played: int = 0
    wins: int = 0
    losses: int = 0
    draws: int = 0


class CompanionRecord(RecordCounts):
    companion: str


class DifficultyRecord(RecordCounts):
    difficulty: str


class StatsOut(BaseModel):
    game: str
    completed: int
    wins: int
    losses: int
    draws: int
    # Wins divided by completed matches, or null before the first completed match.
    win_rate: float | None
    abandoned: int
    in_progress: int
    by_companion: list[CompanionRecord]
    by_difficulty: list[DifficultyRecord]
    favourite_companion: str | None


class GameChatIn(GameRequest):
    message: str
    turn_id: str = Field(default="", pattern=TURN_ID_PATTERN)
    # Earlier table-chat turns from the user's device. Untrusted context; never stored.
    history: list[HistoryTurn] = Field(default_factory=list, max_length=HISTORY_ITEMS)

    @field_validator("message")
    @classmethod
    def bounded_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Write a message before sending.")
        if len(value) > settings.max_message_chars:
            raise ValueError(f"Messages can be up to {settings.max_message_chars:,} characters.")
        return value


class GameChatOut(BaseModel):
    reply: str
    crisis: bool = False
    ai_notice: str | None = None
    remaining: int

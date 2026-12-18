"""Request and response bodies for /games."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.config import settings
from app.games.chess.rules import UCI_PATTERN
from app.schemas.chat import TURN_ID_PATTERN, HistoryTurn

TABLE_LINES = 48
REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"
GAME_KEY_PATTERN = r"^[a-z0-9-]{1,32}$"
FirstPlayer = Literal["human", "companion", "random"]
Actor = Literal["human", "companion"]
Status = Literal["active", "paused", "completed", "abandoned"]
Outcome = Literal["win", "loss", "draw"]
QuizCategory = Literal["mixed", "movie", "movie-clue", "object-guess", "nostalgia", "brain-teasers"]
# Would You Rather: "mixed" is Surprise Me, which leaves out impossible_choices.
ChoiceCategory = Literal["mixed", "love_romance", "funny_relatable", "logical_dilemmas", "emotional_choices",
                         "family_parents", "moral_ethics", "friendship_loyalty", "career_money", "impossible_choices",
                         "childhood_nostalgia", "travel_adventure", "entertainment_gaming", "lifestyle_everyday",
                         "superpowers_fantasy"]
# Love Talk: the six modes, as app.games.love_talk.bank names them.
LoveTalkMode = Literal["bare_minimum", "red_flag_green_flag", "cute_or_cringe", "romantic_or_overrated",
                       "sweet_or_too_much", "love_language"]
# 20 Questions: "any" leaves the category open and undisclosed.
MysteryCategory = Literal["surprise", "animals", "everyday_objects", "food_drinks", "fruits_vegetables",
                          "famous_personalities", "movie_characters", "cartoon_characters", "movies", "places",
                          "technology", "sports", "vehicles", "childhood_nostalgia", "musical_instruments",
                          "fantasy_characters"]
SECRET_CHARS, SECRET_ALIASES = 60, 8
Alias = Annotated[str, Field(min_length=1, max_length=SECRET_CHARS)]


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
    # Colours the user can choose from, where the game has them.
    colours: list[str] = []


class OpponentIn(GameRequest):
    companion: str = Field(min_length=1, max_length=64)
    # Defaults to the match's difficulty.
    difficulty: str | None = Field(default=None, min_length=1, max_length=16)


class QuizSetup(GameRequest):
    """Quiz Battle only. "mixed" is Surprise Me: every category, evenly."""

    category: QuizCategory = "mixed"
    length: Literal[5, 10, 20] = 10


class WouldYouRatherSetup(GameRequest):
    """Would You Rather only. No difficulty, scores or timer: just where the questions come from."""

    category: ChoiceCategory = "mixed"


class LoveTalkSetup(GameRequest):
    """Love Talk only. No difficulty, scores or timer: just the mode. The partner is the match's companion,
    and the language its scenarios show in comes from the account's saved preference, never from here."""

    mode: LoveTalkMode


class TwentyQuestionsSetup(GameRequest):
    """20 Questions only. No difficulty or timer: the category both secrets come from ("surprise" has the
    game pick one and tell both players). The user chooses their secret in the match; a client may lock it
    here instead with `secret` (and other names in `aliases`), or have the game pick it with `from_bank`."""

    category: MysteryCategory = "surprise"
    secret: str | None = Field(default=None, max_length=SECRET_CHARS)
    aliases: list[Alias] = Field(default_factory=list, max_length=SECRET_ALIASES)
    from_bank: bool = False


class MatchCreate(GameRequest):
    game: str = Field(pattern=GAME_KEY_PATTERN)
    # One companion, or `opponents` for games with more seats.
    companion: str | None = Field(default=None, min_length=1, max_length=64)
    opponents: list[OpponentIn] | None = Field(default=None, min_length=1, max_length=3)
    difficulty: str = Field(min_length=1, max_length=16)
    colour: str | None = Field(default=None, min_length=1, max_length=16)
    first: FirstPlayer = "human"
    quiz: QuizSetup | None = None
    would_you_rather: WouldYouRatherSetup | None = None
    twenty_questions: TwentyQuestionsSetup | None = None
    love_talk: LoveTalkSetup | None = None
    # Client-generated. Repeating a request with the same id returns the match it created.
    request_id: str = Field(pattern=REQUEST_ID_PATTERN)

    @model_validator(mode="after")
    def names_the_companions_once(self):
        if (self.companion is None) == (self.opponents is None):
            raise ValueError("Choose a companion, or a list of opponents.")
        return self


class TicTacToeAction(GameRequest):
    cell: int = Field(ge=0, le=8, strict=True)


class RollAction(GameRequest):
    """Ask the server to roll. The value always comes from the server."""

    type: Literal["roll"]


class TokenAction(GameRequest):
    type: Literal["move"]
    token: int = Field(ge=0, le=3, strict=True)


class ChessMoveAction(GameRequest):
    """From one square to another, such as e2e4, with the new piece if a pawn promotes (e7e8q)."""

    uci: str = Field(pattern=UCI_PATTERN)


class ResignAction(GameRequest):
    type: Literal["resign"]


class OfferDrawAction(GameRequest):
    type: Literal["offer_draw"]


class ClaimDrawAction(GameRequest):
    """Claim a draw the rules allow, in this position or by announcing the move that brings it about."""

    type: Literal["claim_draw"]
    uci: str | None = Field(default=None, pattern=UCI_PATTERN)


class NextQuestionAction(GameRequest):
    """Show the next quiz question."""

    type: Literal["next"]


class QuizAnswerAction(GameRequest):
    """Lock in a quiz answer by the letter shown beside it. Whether it's right is decided on the server."""

    type: Literal["answer"]
    option: Literal["a", "b", "c", "d"]


CHALLENGE_CHARS, ANSWER_CHARS = 400, 1_000


def words_given(value: str) -> str:
    if not value.strip():
        raise ValueError("Write something first.")
    return value


class SpinAction(GameRequest):
    """Truth or Dare: start the next turn. The server picks whose it is."""

    type: Literal["spin"]


class ChooseAction(GameRequest):
    """Truth or Dare: the user picks for their own turn."""

    type: Literal["choose"]
    kind: Literal["truth", "dare"]


class ChallengeAction(GameRequest):
    """Truth or Dare: the user's own question or dare for the companion whose turn it is."""

    type: Literal["challenge"]
    text: str = Field(max_length=CHALLENGE_CHARS)
    _given = field_validator("text")(words_given)


class DelegateAction(GameRequest):
    """Truth or Dare: let another companion at the table write the challenge (any of them, if none is named)."""

    type: Literal["delegate"]
    companion: str | None = Field(default=None, min_length=1, max_length=64)


class RespondAction(GameRequest):
    """Truth or Dare: the user's answer to a truth, or how they did a dare."""

    type: Literal["respond"]
    text: str = Field(max_length=ANSWER_CHARS)
    _given = field_validator("text")(words_given)


class SayAction(GameRequest):
    """Truth or Dare: keep talking once a turn is done. `to` is a companion at the table or "everyone"."""

    type: Literal["say"]
    text: str = Field(max_length=ANSWER_CHARS)
    to: str | None = Field(default=None, min_length=1, max_length=64)
    _given = field_validator("text")(words_given)


class SkipAction(GameRequest):
    type: Literal["skip"]


class EndAction(GameRequest):
    """Truth or Dare: finish the session."""

    type: Literal["end"]


QUESTION_CHARS, OPTION_CHARS = 300, 200


class NextRoundAction(GameRequest):
    """Would You Rather: the next question, from another category from now on. Without a category it is
    the plain `next` above."""

    type: Literal["next"]
    category: ChoiceCategory


class AskAction(GameRequest):
    """Would You Rather: the user's own question, for one companion at the table or "everyone"."""

    type: Literal["ask"]
    question: str = Field(max_length=QUESTION_CHARS)
    option_a: str = Field(max_length=OPTION_CHARS)
    option_b: str = Field(max_length=OPTION_CHARS)
    to: str = Field(min_length=1, max_length=64)
    _given = field_validator("question", "option_a", "option_b")(words_given)


class ChoiceAction(GameRequest):
    """Would You Rather: the user's own choice, by the letter shown beside it."""

    type: Literal["vote"]
    option: Literal["A", "B"]


class PassAction(GameRequest):
    """Would You Rather: don't choose this time."""

    type: Literal["pass"]


class RetryAction(GameRequest):
    """Would You Rather: try again for companions whose choice failed."""

    type: Literal["retry"]


class RevealAction(GameRequest):
    """Would You Rather: go on without the companions who couldn't choose."""

    type: Literal["reveal"]


CLUE_CHARS, GUESS_CHARS = 200, 60


class SecretAction(GameRequest):
    """20 Questions: the user locks their secret word, from the match's category, once the match has started."""

    type: Literal["secret"]
    text: str | None = Field(default=None, max_length=SECRET_CHARS)
    aliases: list[Alias] = Field(default_factory=list, max_length=SECRET_ALIASES)
    from_bank: bool = False


class ClueQuestionAction(GameRequest):
    """20 Questions: the user's clue question about the companion's secret, on their turn."""

    type: Literal["question"]
    text: str = Field(max_length=CLUE_CHARS)
    _given = field_validator("text")(words_given)


class FinalGuessAction(GameRequest):
    """20 Questions: the user's final guess, on their turn."""

    type: Literal["guess"]
    text: str = Field(max_length=GUESS_CHARS)
    _given = field_validator("text")(words_given)


class HostAnswerAction(GameRequest):
    """20 Questions: the user answers the companion's question about the user's secret. "unknown" is Not sure."""

    type: Literal["host_answer"]
    answer: Literal["yes", "no", "sometimes", "unknown"]


class JudgeAction(GameRequest):
    """20 Questions: the user says whether a guess the game couldn't judge names their secret."""

    type: Literal["judge"]
    correct: bool = Field(strict=True)


class MoveIn(GameRequest):
    action: (TicTacToeAction | RollAction | TokenAction | ChessMoveAction | ResignAction | OfferDrawAction
             | ClaimDrawAction | NextQuestionAction | QuizAnswerAction | SpinAction | ChooseAction | ChallengeAction
             | DelegateAction | RespondAction | SayAction | SkipAction | EndAction | NextRoundAction | AskAction
             | ChoiceAction | PassAction | RetryAction | RevealAction | SecretAction | ClueQuestionAction
             | FinalGuessAction | HostAnswerAction | JudgeAction)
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
    seat: int
    action: dict[str, Any]    # Tic-Tac-Toe: {"cell": 0-8}. Ludo, Chess: what happened.
    created_at: datetime


class ReactionOut(BaseModel):
    event: str
    text: str
    language: str
    version: int
    companion: str | None = None    # who says it
    seq: int | None = None    # the move it's about, in games that replay several moves at once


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
    # Ludo: colours, tokens, turn, phase, dice, legal_tokens, ranking and stats per seat.
    # Chess: fen, turn, check, san, captured, claim, draw_offer and how the game ended.
    # Quiz Battle: phase, the open question without its answer, scores, time left, and the
    # answer and everyone's choices once a question closes.
    position: dict[str, Any]
    turn: Actor | None
    # The user's legal moves now (empty unless it is the user's turn in an active match).
    legal_moves: list[Any]
    outcome: Outcome | None
    winner: Actor | None
    winning_cells: list[int] | None
    # Every move, or the latest ones in long games such as Ludo and Chess. `seq` never repeats.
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
    companions: list[str]
    difficulty: str
    status: Status
    outcome: Outcome | None
    position: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class PgnOut(BaseModel):
    filename: str
    pgn: str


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


class TableLine(HistoryTurn):
    """One earlier line of table talk. The optional fields matter only with two or more companions."""

    id: str = Field(default="", max_length=80)
    speaker: str | None = Field(default=None, max_length=64)    # which companion said it
    to: str | None = Field(default=None, max_length=64)         # who the user said it to
    reaction: bool = False                                      # an automatic remark about the game


class GameChatIn(GameRequest):
    message: str
    # Which companion at the table to talk to. Defaults to the first.
    companion: str | None = Field(default=None, min_length=1, max_length=64)
    # Talk to the whole table instead. Means nothing when there is only one companion.
    everyone: bool = False
    turn_id: str = Field(default="", pattern=TURN_ID_PATTERN)
    # Earlier table talk from the user's device. Untrusted context; never stored.
    history: list[TableLine] = Field(default_factory=list, max_length=TABLE_LINES)

    @field_validator("message")
    @classmethod
    def bounded_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Write a message before sending.")
        if len(value) > settings.max_message_chars:
            raise ValueError(f"Messages can be up to {settings.max_message_chars:,} characters.")
        return value


class TableReply(BaseModel):
    companion: str
    text: str
    crisis: bool = False


class GameChatOut(BaseModel):
    # The first reply. `replies` has them all, in the order they were said.
    reply: str
    crisis: bool = False
    ai_notice: str | None = None
    remaining: int
    replies: list[TableReply]
    # Who the message turned out to be for: a companion, or "everyone".
    to: str
    # True when this repeats the answer to a message sent twice.
    replayed: bool = False

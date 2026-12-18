"""Would You Rather's question bank, read from questions.json once per process.

Each record is a question with two options: {id, persona, category, language, question, option_a,
option_b, group_safe, adults_only}. `persona` is "universal" or the companion who would naturally
bring the question up; it never limits who may answer it. Records are checked before use and a bad one
is left out, never repaired. The file holds questions only: no answers, choices or reactions.

A question whose two options repeat an earlier question's, in either order, counts as a duplicate and
is left out, so a reversed copy is never shown as a new question.

`question`, `option_a` and `option_b` may each be written in both content languages, {"en": ...,
"hinglish": ...} (app.games.localized), all three or none. A bilingual record's `language` is the one it
was first written in, "english" or "hinglish", and its fields keep that wording, so play reads exactly
what it read before the translation was added; `in_language` gives the other. Option A stays option A
in every language.

The flags describe a question; they don't decide who may see it. A question of an adults-only companion
counts as adults only whatever its flag says, and the caller checks the account's age and the table.
"""
import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from app.games import localized
from app.personas.registry import CHARACTERS

PATH = Path(__file__).with_name("questions.json")
UNIVERSAL = "universal"
MIXED = "mixed"         # Surprise Me
CATEGORIES = ("love_romance", "funny_relatable", "logical_dilemmas", "emotional_choices", "family_parents",
              "moral_ethics", "friendship_loyalty", "career_money", "impossible_choices", "childhood_nostalgia",
              "travel_adventure", "entertainment_gaming", "lifestyle_everyday", "superpowers_fantasy")
# Fictional life-or-death dilemmas. Never part of Surprise Me: only when chosen by name.
SENSITIVE = frozenset({"impossible_choices"})
LANGUAGES = ("hinglish", "english", "hindi")
ID = re.compile(r"^wyr_(?P<persona>[a-z]+)_(?P<number>\d{3,})$")
FIELDS = {"id", "persona", "category", "language", "question", "option_a", "option_b", "group_safe", "adults_only"}
TEXTS = ("question", "option_a", "option_b")     # what players read: plain text or both languages
MAX_QUESTION, MAX_OPTION = 300, 200


@dataclass(frozen=True)
class Question:
    id: str
    persona: str
    category: str
    language: str
    question: str
    option_a: str
    option_b: str
    group_safe: bool
    adults_only: bool
    # A bilingual record's wordings, (language, question, option_a, option_b) for each content language.
    # Empty for a record written in one language.
    wordings: tuple[tuple[str, str, str, str], ...] = ()

    @property
    def text(self) -> str:
        """Everything a player reads, for telling close questions apart."""
        return f"{self.question} {self.option_a} {self.option_b}"

    @property
    def languages(self) -> tuple[str, ...]:
        """The languages this question can be shown in."""
        return tuple(wording[0] for wording in self.wordings) or (self.language,)

    def in_language(self, language: str) -> "Question":
        """The question and both options in `language`, a content language. A question written in one
        language comes back as it is, still labelled with its own language."""
        language = localized.content(language)
        for found, question, option_a, option_b in self.wordings:
            if found == language:
                return replace(self, language=language, question=question, option_a=option_a, option_b=option_b)
        return self


@dataclass(frozen=True)
class Bank:
    questions: tuple[Question, ...]
    rejected: tuple[tuple[str, str], ...] = ()     # (id or position, reason)

    def by_id(self, question_id: str) -> Question | None:
        index = self.__dict__.get("_by_id")
        if index is None:
            index = {question.id: question for question in self.questions}
            object.__setattr__(self, "_by_id", index)
        return index.get(question_id)

    def eligible(self, companions: list[str], category: str, *, group: bool, adult: bool) -> list[Question]:
        """Questions for this table: universal ones and those of the companions at it, in `category`
        (Surprise Me leaves out the sensitive ones), group-safe at a table of two or more companions, and
        never adults-only ones for a profile that isn't an adult's."""
        return [question for question in self.questions
                if (question.persona == UNIVERSAL or question.persona in companions)
                and (question.category == category if category != MIXED else question.category not in SENSITIVE)
                and (question.group_safe or not group) and (adult or not question.adults_only)]


def _clean(text: str) -> str:
    return " ".join(text.split())


def _wordings(record: dict) -> dict[str, tuple[str, str, str]] | str:
    """The record's question and options by language (its own language, or both of a bilingual record's),
    or why they can't be read."""
    values = [record[key] for key in TEXTS]
    if all(isinstance(value, str) for value in values):
        return {record["language"]: tuple(_clean(value) for value in values)}
    for key, value in zip(TEXTS, values):
        if reason := localized.problem(value):
            return f"{key}: {reason}"
    if localized.mixed(values):
        return "only some text is in both languages"
    if record["language"] not in localized.LANGUAGES:
        return "a bilingual record's language must be english or hinglish"
    by_field = [localized.wordings(value, record["language"]) for value in values]
    return {language: tuple(_clean(field[language]) for field in by_field) for language in localized.LANGUAGES}


def problem(record: object) -> str | None:
    """Why a record can't be used, or None."""
    if not isinstance(record, dict):
        return "not an object"
    missing = FIELDS - record.keys()
    if missing:
        return "missing " + ", ".join(sorted(missing))
    if extra := record.keys() - FIELDS:
        return "unknown field " + ", ".join(sorted(extra))
    if not all(isinstance(record[key], str) for key in FIELDS - {"group_safe", "adults_only", *TEXTS}) \
            or not all(isinstance(record[key], (str, dict)) for key in TEXTS):
        return "a text field isn't text"
    if not isinstance(record["group_safe"], bool) or not isinstance(record["adults_only"], bool):
        return "group_safe and adults_only must be true or false"
    if record["persona"] != UNIVERSAL and record["persona"] not in CHARACTERS:
        return "unknown persona"
    if record["category"] not in CATEGORIES:
        return "unknown category"
    if record["language"] not in LANGUAGES:
        return "unknown language"
    found = ID.match(record["id"])
    if not found or found["persona"] != record["persona"]:
        return "id doesn't match wyr_persona_number"
    wordings = _wordings(record)
    if isinstance(wordings, str):
        return wordings
    for question, a, b in wordings.values():
        if not 10 <= len(question) <= MAX_QUESTION:
            return "question length"
        if not (1 <= len(a) <= MAX_OPTION and 1 <= len(b) <= MAX_OPTION):
            return "option length"
        if a.casefold() == b.casefold():
            return "the two options are the same"
    return None


def read(records: list) -> Bank:
    """Check every record. Later copies of an ID, or of a question's two options in either order and in
    any of its languages, are rejected as duplicates."""
    questions, rejected = [], []
    ids, pairs = set(), set()
    for position, record in enumerate(records):
        name = record.get("id") if isinstance(record, dict) and isinstance(record.get("id"), str) else f"#{position}"
        if reason := problem(record):
            rejected.append((name, reason))
            continue
        wordings = _wordings(record)
        own = {frozenset((a.casefold(), b.casefold())) for _, a, b in wordings.values()}
        if record["id"] in ids or own & pairs:
            rejected.append((name, "duplicate"))
            continue
        ids.add(record["id"])
        pairs.update(own)
        persona = record["persona"]
        adults = record["adults_only"] or (persona != UNIVERSAL and CHARACTERS[persona].category.adults_only)
        bilingual = tuple((language, *wordings[language]) for language in wordings) if len(wordings) > 1 else ()
        questions.append(Question(record["id"], persona, record["category"], record["language"],
                                  *wordings[record["language"]], record["group_safe"], adults, bilingual))
    return Bank(tuple(questions), tuple(rejected))


def load_file(path: Path) -> Bank:
    """The bank in `path`. A file that isn't a JSON list gives an empty bank, and play continues without it."""
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Bank((), (("file", "unreadable or not JSON"),))
    if not isinstance(records, list):
        return Bank((), (("file", "not a list"),))
    return read(records)


@lru_cache
def load() -> Bank:
    return load_file(PATH)

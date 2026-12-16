"""Truth or Dare's prompt bank: what companions ask the user, read from prompts.json once per process.

Each record is spoken by one companion to the user: {id, persona, type, target, category, language,
prompt, group_safe, adults_only}. Records are checked before use and a bad one is left out, never
repaired. Records aimed at a companion (`target: "companion"`) are ignored: companions' challenges to
each other are written during the game.

The file's flags describe a prompt; they don't decide who may see it. A prompt of an adults-only
companion counts as adults only whatever its flag says, and the caller checks the account's age.

`prompt` may be written in both content languages, {"en": ..., "hinglish": ...} (app.games.localized).
A bilingual record's `language` is the one it was first written in, "english" or "hinglish", and `text`
keeps that wording, so play reads what it read before the translation was added; `in_language` gives
the other.
"""
import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from app.games import localized
from app.personas.registry import CHARACTERS

PATH = Path(__file__).with_name("prompts.json")
TYPES = ("truth", "dare")
CATEGORIES = ("funny_playful", "emotional_self_expression", "relationship_bonding", "creative_challenges",
              "nostalgia_memories", "hypothetical_situations")
LANGUAGES = ("hinglish", "english", "hindi")
ID = re.compile(r"^(?P<persona>[a-z]+)_(?P<type>truth|dare)_(?P<number>\d{3,})$")
FIELDS = {"id", "persona", "type", "target", "category", "language", "prompt", "group_safe", "adults_only"}
MAX_PROMPT = 300


@dataclass(frozen=True)
class Prompt:
    id: str
    persona: str
    type: str
    category: str
    language: str
    text: str
    group_safe: bool
    adults_only: bool
    # A bilingual record's wordings, (language, text) for each content language. Empty for a record
    # written in one language.
    wordings: tuple[tuple[str, str], ...] = ()

    @property
    def languages(self) -> tuple[str, ...]:
        """The languages this prompt can be shown in."""
        return tuple(wording[0] for wording in self.wordings) or (self.language,)

    def in_language(self, language: str) -> "Prompt":
        """The prompt in `language`, a content language. A prompt written in one language comes back as
        it is, still labelled with its own language."""
        language = localized.content(language)
        for found, text in self.wordings:
            if found == language:
                return replace(self, language=language, text=text)
        return self


@dataclass(frozen=True)
class Bank:
    prompts: tuple[Prompt, ...]
    rejected: tuple[tuple[str, str], ...] = ()     # (id or position, reason)
    ignored: int = 0                               # well-formed records not aimed at the user

    def by_id(self, prompt_id: str) -> Prompt | None:
        return self._index().get(prompt_id)

    def _index(self) -> dict[str, Prompt]:
        index = self.__dict__.get("_by_id")
        if index is None:
            index = {prompt.id: prompt for prompt in self.prompts}
            object.__setattr__(self, "_by_id", index)
        return index

    def eligible(self, persona: str, kind: str, *, group: bool, adult: bool) -> list[Prompt]:
        """Prompts `persona` may ask the user. A table with two or more companions needs group-safe ones."""
        return [prompt for prompt in self.prompts
                if prompt.persona == persona and prompt.type == kind and (prompt.group_safe or not group)
                and (adult or not prompt.adults_only)]


def _wordings(record: dict) -> dict[str, str] | str:
    """The prompt as written, by language (its own language, or both of a bilingual record's), or why it
    can't be read."""
    value = record["prompt"]
    if isinstance(value, str):
        return {record["language"]: value}
    if reason := localized.problem(value):
        return f"prompt: {reason}"
    if record["language"] not in localized.LANGUAGES:
        return "a bilingual record's language must be english or hinglish"
    return localized.wordings(value, record["language"])


def problem(record: object) -> str | None:
    """Why a record can't be used, or None."""
    if not isinstance(record, dict):
        return "not an object"
    missing = FIELDS - record.keys()
    if missing:
        return "missing " + ", ".join(sorted(missing))
    if extra := record.keys() - FIELDS:
        return "unknown field " + ", ".join(sorted(extra))
    if not all(isinstance(record[key], str) for key in FIELDS - {"group_safe", "adults_only", "prompt"}) \
            or not isinstance(record["prompt"], (str, dict)):
        return "a text field isn't text"
    if not isinstance(record["group_safe"], bool) or not isinstance(record["adults_only"], bool):
        return "group_safe and adults_only must be true or false"
    if record["persona"] not in CHARACTERS:
        return "unknown persona"
    if record["type"] not in TYPES:
        return "type must be truth or dare"
    if record["target"] not in ("user", "companion"):
        return "target must be user or companion"
    if record["category"] not in CATEGORIES:
        return "unknown category"
    if record["language"] not in LANGUAGES:
        return "unknown language"
    found = ID.match(record["id"])
    if not found or found["persona"] != record["persona"] or found["type"] != record["type"]:
        return "id doesn't match persona_type_number"
    wordings = _wordings(record)
    if isinstance(wordings, str):
        return wordings
    for text in map(str.strip, wordings.values()):
        if not 10 <= len(text) <= MAX_PROMPT:
            return "prompt length"
        if record["type"] == "truth" and not text.endswith("?"):
            return "a truth must be a question"
    return None


def read(records: list) -> Bank:
    """Check every record. Duplicates of an ID, or of a text in any language, after the first are rejected."""
    prompts, rejected, ignored = [], [], 0
    ids, texts = set(), set()
    for position, record in enumerate(records):
        name = record.get("id") if isinstance(record, dict) and isinstance(record.get("id"), str) else f"#{position}"
        if reason := problem(record):
            rejected.append((name, reason))
            continue
        if record["target"] != "user":
            ignored += 1
            continue
        wordings = {language: " ".join(text.split()) for language, text in _wordings(record).items()}
        own = {text.casefold() for text in wordings.values()}
        if record["id"] in ids or own & texts:
            rejected.append((name, "duplicate"))
            continue
        ids.add(record["id"])
        texts.update(own)
        adults = record["adults_only"] or CHARACTERS[record["persona"]].category.adults_only
        bilingual = tuple(wordings.items()) if localized.is_bilingual(record["prompt"]) else ()
        prompts.append(Prompt(record["id"], record["persona"], record["type"], record["category"], record["language"],
                              wordings[record["language"]], record["group_safe"], adults, bilingual))
    return Bank(tuple(prompts), tuple(rejected), ignored)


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

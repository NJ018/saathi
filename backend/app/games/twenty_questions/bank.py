"""20 Questions' mysteries, read from mysteries.json once per process.

Each record is one thing a companion can host: {id, answer, aliases, category, attributes, group_safe,
adults_only}. `aliases` are other names that count as a correct guess (English, Hindi and Hinglish).
`attributes` are facts about the thing that the game can answer questions from without a model:
true, false or "sometimes" when it depends. A fact that isn't recorded is unknown, never guessed.

Records are checked before use and a bad one is left out, never repaired. A record whose answer or
alias is another record's name is left out too, so a guess can only ever match one mystery.

A record may add `display_answer`, what to call the thing at the reveal in each content language:
{"en": ..., "hinglish": ...} (app.games.localized). Each must already be the answer or an alias, so a
display name is always a right guess and never a new name; `answer` stays the canonical one, and
`display_name` falls back to it.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.games import localized
from app.games.twenty_questions import wording

PATH = Path(__file__).with_name("mysteries.json")
ANY = "any"     # no category chosen: any of them, and none disclosed
CATEGORIES = ("animals", "everyday_objects", "food_drinks", "fruits_vegetables", "famous_personalities",
              "movie_characters", "cartoon_characters", "movies", "places", "technology", "sports", "vehicles",
              "childhood_nostalgia", "musical_instruments", "fantasy_characters")
ID = re.compile(r"^tq_(?P<category>[a-z_]+)_(?P<number>\d{3,})$")
FACT = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
FIELDS = {"id", "answer", "aliases", "category", "attributes", "group_safe", "adults_only"}
OPTIONAL = {"display_answer"}
MAX_NAME, MAX_ALIASES = 60, 12


@dataclass(frozen=True)
class Mystery:
    id: str
    answer: str
    aliases: tuple[str, ...]
    category: str
    attributes: tuple[tuple[str, bool | str], ...]
    group_safe: bool
    adults_only: bool
    display: tuple[tuple[str, str], ...] = ()      # (language, name) from display_answer, if the record has one

    def display_name(self, language: str) -> str:
        """What to call the mystery in `language`, a content language, once it's revealed."""
        language = localized.content(language)
        return next((name for found, name in self.display if found == language), self.answer)

    @property
    def text(self) -> str:
        """What selection compares when keeping consecutive picks apart."""
        return self.answer

    @property
    def facts(self) -> dict[str, bool | str]:
        return dict(self.attributes)

    @property
    def names(self) -> tuple[str, ...]:
        return wording.names_of(self.answer, self.aliases)


@dataclass(frozen=True)
class Bank:
    mysteries: tuple[Mystery, ...]
    rejected: tuple[tuple[str, str], ...] = ()     # (id or position, reason)

    def _index(self, key: str, build):
        index = self.__dict__.get(key)
        if index is None:
            index = build()
            object.__setattr__(self, key, index)
        return index

    def by_id(self, mystery_id: str) -> Mystery | None:
        return self._index("_by_id", lambda: {mystery.id: mystery for mystery in self.mysteries}).get(mystery_id)

    def named(self, text: str) -> Mystery | None:
        """The mystery `text` names, by its answer or an alias, if any."""
        index = self._index("_by_name", lambda: {found: mystery for mystery in self.mysteries for found in mystery.names})
        found = wording.name(text)
        if found in index:
            return index[found]
        plural = " ".join(map(wording.singular, found.split()))
        return next((mystery for known, mystery in index.items()
                     if " ".join(map(wording.singular, known.split())) == plural), None) if found else None

    @property
    def all_names(self) -> frozenset[str]:
        """Every name the bank knows, for telling a question that names one particular thing."""
        return self._index("_names", lambda: frozenset(found for mystery in self.mysteries for found in mystery.names))

    def eligible(self, category: str, *, group: bool, adult: bool) -> list[Mystery]:
        """Mysteries for this table: in `category` (any of them for ANY), group-safe at a table of two or more
        companions, and never adults-only ones for a profile that isn't an adult's."""
        return [mystery for mystery in self.mysteries
                if (category == ANY or mystery.category == category)
                and (mystery.group_safe or not group) and (adult or not mystery.adults_only)]


def _clean(text: str) -> str:
    return " ".join(text.split())


def problem(record: object) -> str | None:
    """Why a record can't be used, or None."""
    if not isinstance(record, dict):
        return "not an object"
    if missing := FIELDS - record.keys():
        return "missing " + ", ".join(sorted(missing))
    if extra := record.keys() - FIELDS - OPTIONAL:
        return "unknown field " + ", ".join(sorted(extra))
    if not isinstance(record["id"], str) or not isinstance(record["answer"], str):
        return "id and answer must be text"
    if not isinstance(record["group_safe"], bool) or not isinstance(record["adults_only"], bool):
        return "group_safe and adults_only must be true or false"
    if record["category"] not in CATEGORIES:
        return "unknown category"
    found = ID.match(record["id"])
    if not found or found["category"] != record["category"]:
        return "id doesn't match tq_category_number"
    if not 1 <= len(_clean(record["answer"])) <= MAX_NAME or not wording.name(record["answer"]):
        return "answer length"
    aliases = record["aliases"]
    if not isinstance(aliases, list) or len(aliases) > MAX_ALIASES:
        return "aliases must be a short list"
    if not all(isinstance(alias, str) and 1 <= len(_clean(alias)) <= MAX_NAME and wording.name(alias)
               for alias in aliases):
        return "an alias is empty, too long or not text"
    facts = record["attributes"]
    if not isinstance(facts, dict) or not facts:
        return "attributes must be a non-empty object"
    if not all(isinstance(key, str) and FACT.match(key) for key in facts):
        return "an attribute name isn't snake_case"
    if not all(value is True or value is False or value == wording.SOMETIMES for value in facts.values()):
        return 'an attribute must be true, false or "sometimes"'
    if "display_answer" in record:
        shown = record["display_answer"]
        if not localized.is_bilingual(shown) or localized.problem(shown):
            return "display_answer must give en and hinglish names"
        if not {wording.name(text) for text in shown.values()} <= set(wording.names_of(record["answer"], aliases)):
            return "display_answer must be the answer or an alias"
    return None


def read(records: list) -> Bank:
    """Check every record. A later copy of an ID, or a record sharing a name with an earlier one, is
    rejected as a duplicate."""
    mysteries, rejected = [], []
    ids, names = set(), set()
    for position, record in enumerate(records):
        label = record.get("id") if isinstance(record, dict) and isinstance(record.get("id"), str) else f"#{position}"
        if reason := problem(record):
            rejected.append((label, reason))
            continue
        aliases = tuple(dict.fromkeys(_clean(alias) for alias in record["aliases"]))
        own = wording.names_of(record["answer"], aliases)
        if record["id"] in ids or names & set(own):
            rejected.append((label, "duplicate"))
            continue
        ids.add(record["id"])
        names.update(own)
        shown = record.get("display_answer")
        display = tuple((language, _clean(localized.resolve_localized_text(shown, language)))
                        for language in localized.LANGUAGES) if shown else ()
        mysteries.append(Mystery(record["id"], _clean(record["answer"]), aliases, record["category"],
                                 tuple(sorted(record["attributes"].items())), record["group_safe"],
                                 record["adults_only"], display))
    return Bank(tuple(mysteries), tuple(rejected))


def load_file(path: Path) -> Bank:
    """The bank in `path`. A file that isn't a JSON list gives an empty bank: companions can't host, and the
    user can still host their own secret."""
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

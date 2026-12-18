"""Love Talk's scenario files and their contract.

The six files sit beside the engine in scenarios/ (SOURCE), one mode each, so the deployed backend has
them. Each record is {id, mode, category, language, scenario, option_a, option_b, adults_only}. Records
are checked and a bad one is left out, never repaired, as in the other banks. `load` reads all six once
per process.

Five modes answer every scenario with the same two labels (LABELS). The labels stay plain text, exactly
as written there: they are the mode's own vocabulary, and the screens word them. Love Language gives
each scenario its own two options instead, and its category names the two love languages compared.

`scenario`, and Love Language's options, may be written in both content languages, {"en": ...,
"hinglish": ...} (app.games.localized): a record is plain or bilingual throughout. A bilingual record's
`language` is the one it was first written in, "english" or "hinglish", and its fields keep that
wording; `in_language` gives the other.
"""
import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from app.games import localized

SOURCE = Path(__file__).resolve().parent / "scenarios"
PREFIXES = {"bare_minimum": "bm", "cute_or_cringe": "cc", "red_flag_green_flag": "rf",
            "romantic_or_overrated": "ro", "sweet_or_too_much": "st", "love_language": "ll"}
MODES = tuple(PREFIXES)
LABELS = {"bare_minimum": ("Bare Minimum", "Special Treatment"), "cute_or_cringe": ("Cute", "Cringe"),
          "red_flag_green_flag": ("Red Flag", "Green Flag"), "romantic_or_overrated": ("Romantic", "Overrated"),
          "sweet_or_too_much": ("Sweet", "Too Much")}
LOVE_LANGUAGES = ("words_of_affirmation", "quality_time", "acts_of_service", "thoughtful_gifts", "physical_affection")
FIELDS = {"id", "mode", "category", "language", "scenario", "option_a", "option_b", "adults_only"}
CATEGORY = re.compile(r"^[a-z]+(?:_[a-z]+)*$")
MAX_SCENARIO, MAX_OPTION = 300, 200


@dataclass(frozen=True)
class Scenario:
    id: str
    mode: str
    category: str
    language: str
    scenario: str
    option_a: str
    option_b: str
    adults_only: bool
    # A bilingual record's wordings, (language, scenario, option_a, option_b) for each content language.
    # Empty for a record written in one language.
    wordings: tuple[tuple[str, str, str, str], ...] = ()

    @property
    def text(self) -> str:
        """The scenario as written, the wording selection compares (as a prompt's or question's text)."""
        return self.scenario

    @property
    def languages(self) -> tuple[str, ...]:
        return tuple(wording[0] for wording in self.wordings) or (self.language,)

    def in_language(self, language: str) -> "Scenario":
        """The scenario and its options in `language`, a content language. A record written in one
        language comes back as it is."""
        language = localized.content(language)
        for found, scenario, option_a, option_b in self.wordings:
            if found == language:
                return replace(self, language=language, scenario=scenario, option_a=option_a, option_b=option_b)
        return self


@dataclass(frozen=True)
class Bank:
    mode: str
    scenarios: tuple[Scenario, ...]
    rejected: tuple[tuple[str, str], ...] = ()     # (id or position, reason)


def _clean(text: str) -> str:
    return " ".join(text.split())


def _category_problem(mode: str, category: str) -> str | None:
    if not CATEGORY.match(category):
        return "category isn't snake_case"
    if mode == "love_language":
        first, _, second = category.partition("_vs_")
        if first not in LOVE_LANGUAGES or second not in LOVE_LANGUAGES or first == second:
            return "a Love Language category must compare two love languages"
    return None


def _wordings(record: dict) -> dict[str, tuple[str, str, str]] | str:
    """The scenario and options by language, or why they can't be read. Fixed labels are the same in each."""
    keys = ("scenario", "option_a", "option_b") if record["mode"] not in LABELS else ("scenario",)
    values = [record[key] for key in keys]
    if all(isinstance(value, str) for value in values):
        found = {record["language"]: [_clean(value) for value in values]}
    else:
        for key, value in zip(keys, values):
            if reason := localized.problem(value):
                return f"{key}: {reason}"
        if localized.mixed(values):
            return "only some text is in both languages"
        found = {language: [_clean(localized.resolve_localized_text(value, language)) for value in values]
                 for language in localized.LANGUAGES}
    labels = LABELS.get(record["mode"])
    return {language: (texts[0], *(labels or texts[1:])) for language, texts in found.items()}


def problem(record: object, mode: str) -> str | None:
    """Why a record of `mode`'s file can't be used, or None."""
    if not isinstance(record, dict):
        return "not an object"
    if missing := FIELDS - record.keys():
        return "missing " + ", ".join(sorted(missing))
    if extra := record.keys() - FIELDS:
        return "unknown field " + ", ".join(sorted(extra))
    if not all(isinstance(record[key], str) for key in ("id", "mode", "category", "language")):
        return "a text field isn't text"
    if not all(isinstance(record[key], (str, dict)) for key in ("scenario", "option_a", "option_b")):
        return "a text field isn't text"
    if not isinstance(record["adults_only"], bool):
        return "adults_only must be true or false"
    if record["mode"] != mode:
        return "mode doesn't match the file"
    if not re.fullmatch(PREFIXES[mode] + r"_\d{4}", record["id"]):
        return f"id doesn't match {PREFIXES[mode]}_number"
    if reason := _category_problem(mode, record["category"]):
        return reason
    if record["language"] not in localized.LANGUAGES:
        return "language must be english or hinglish"
    if mode in LABELS and (record["option_a"], record["option_b"]) != LABELS[mode]:
        return "options must be the mode's own labels"
    wordings = _wordings(record)
    if isinstance(wordings, str):
        return wordings
    for scenario, a, b in wordings.values():
        if not 10 <= len(scenario) <= MAX_SCENARIO:
            return "scenario length"
        if not (1 <= len(a) <= MAX_OPTION and 1 <= len(b) <= MAX_OPTION):
            return "option length"
        if a.casefold() == b.casefold():
            return "the two options are the same"
    return None


def read(records: list, mode: str) -> Bank:
    """Check every record of `mode`'s file. A later copy of an ID, or of a scenario in any of its
    languages, is rejected as a duplicate."""
    if mode not in MODES:
        return Bank(mode, (), (("file", "unknown mode"),))
    scenarios, rejected = [], []
    ids, texts = set(), set()
    for position, record in enumerate(records):
        name = record.get("id") if isinstance(record, dict) and isinstance(record.get("id"), str) else f"#{position}"
        if reason := problem(record, mode):
            rejected.append((name, reason))
            continue
        wordings = _wordings(record)
        own = {scenario.casefold() for scenario, _, _ in wordings.values()}
        if record["id"] in ids or own & texts:
            rejected.append((name, "duplicate"))
            continue
        ids.add(record["id"])
        texts.update(own)
        bilingual = tuple((language, *wordings[language]) for language in wordings) if len(wordings) > 1 else ()
        scenarios.append(Scenario(record["id"], mode, record["category"], record["language"],
                                  *wordings[record["language"]], record["adults_only"], bilingual))
    return Bank(mode, tuple(scenarios), tuple(rejected))


def load_file(path: Path) -> Bank:
    """The scenarios in `path`, whose name is its mode. A file that isn't a JSON list gives an empty bank."""
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Bank(path.stem, (), (("file", "unreadable or not JSON"),))
    if not isinstance(records, list):
        return Bank(path.stem, (), (("file", "not a list"),))
    return read(records, path.stem)


def load_all(directory: Path = SOURCE) -> dict[str, Bank]:
    """Every mode's file in `directory`."""
    return {mode: load_file(directory / f"{mode}.json") for mode in MODES}


@dataclass(frozen=True)
class Library:
    """All six modes, as the game plays them."""

    banks: dict[str, Bank]

    def scenarios(self, mode: str, *, adult: bool) -> list[Scenario]:
        """`mode`'s scenarios, never an adults-only one for a profile that isn't an adult's."""
        bank = self.banks.get(mode)
        return [scenario for scenario in bank.scenarios if adult or not scenario.adults_only] if bank else []

    def by_id(self, scenario_id: str) -> Scenario | None:
        index = self.__dict__.get("_by_id")
        if index is None:
            index = {scenario.id: scenario for bank in self.banks.values() for scenario in bank.scenarios}
            object.__setattr__(self, "_by_id", index)
        return index.get(scenario_id)


@lru_cache
def load() -> Library:
    return Library(load_all())

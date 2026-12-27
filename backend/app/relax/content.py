"""Curated Relax Together content: bedtime stories, guided relaxation scripts, gratitude prompts and
activity cues, all written for JoySide AI. Files live in `content/` and are checked when first loaded, so a
broken file stops the app rather than showing half a story.

Every text has English and Roman Hinglish. Devanagari Hindi is complete for scripts, prompts and cues,
and for the stories that have it; a story without Hindi says so through its `languages`, and nothing
here quietly swaps one language for another.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from math import ceil
from pathlib import Path

from app.relax.activities import LANGUAGES

ROOT = Path(__file__).with_name("content")
CATEGORIES = ("nature", "animals", "cozy", "fantasy", "adventure", "village")
REQUIRED = ("english", "hinglish")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
LATIN = re.compile(r"[A-Za-z]")
WORD = re.compile(r"[\w\u0900-\u097F']+")
STORY_WORDS = (250, 650)            # English telling, which the other languages follow
READING_PACE = 130                  # words a minute, read aloud slowly at bedtime
SCRIPT_MINUTES = (3, 5, 10)
MIN_STEP_GAP = 15                   # seconds between instructions, at the shortest length


class ContentError(ValueError):
    pass


def words(text: str) -> int:
    return len(WORD.findall(text))


def check_script(where: str, language: str, text: str) -> None:
    """Hindi in Devanagari, English and Hinglish in Roman letters, never mixed."""
    if not text.strip():
        raise ContentError(f"{where}: empty {language} text")
    if language == "hindi":
        if LATIN.search(text):
            raise ContentError(f"{where}: Roman letters in Hindi text")
        if not DEVANAGARI.search(text):
            raise ContentError(f"{where}: Hindi text without Devanagari")
    elif DEVANAGARI.search(text):
        raise ContentError(f"{where}: Devanagari in {language} text")


def localized(where: str, value: object, *, hindi: bool = True) -> dict[str, str]:
    """A text in every required language (and Hindi when `hindi`), each in the right script."""
    if not isinstance(value, dict):
        raise ContentError(f"{where}: expected a text in each language")
    needed = (*REQUIRED, "hindi") if hindi else REQUIRED
    if missing := [language for language in needed if language not in value]:
        raise ContentError(f"{where}: missing {', '.join(missing)}")
    if unknown := sorted(set(value) - set(LANGUAGES)):
        raise ContentError(f"{where}: unsupported language {', '.join(unknown)}")
    for language, text in value.items():
        if not isinstance(text, str):
            raise ContentError(f"{where}: {language} text must be a string")
        check_script(where, language, text)
    return dict(value)


@dataclass(frozen=True)
class Story:
    id: str
    category: str
    ages: str
    title: dict[str, str]
    paragraphs: dict[str, tuple[str, ...]]

    @property
    def languages(self) -> tuple[str, ...]:
        return tuple(language for language in LANGUAGES if language in self.paragraphs)

    def words(self, language: str) -> int:
        return sum(words(paragraph) for paragraph in self.paragraphs[language])

    def minutes(self, language: str) -> int:
        return max(1, ceil(self.words(language) / READING_PACE))


@dataclass(frozen=True)
class Step:
    at: int                         # seconds into the script at its base length
    text: dict[str, str]


@dataclass(frozen=True)
class Script:
    id: str
    theme: str
    base_seconds: int
    title: dict[str, str]
    summary: dict[str, str]
    steps: tuple[Step, ...]

    def timeline(self, minutes: int) -> list[int]:
        """Each step's start, in seconds, when the script runs for `minutes`."""
        scale = minutes * 60 / self.base_seconds
        return [round(step.at * scale) for step in self.steps]


@dataclass(frozen=True)
class Prompt:
    id: str
    theme: str
    text: dict[str, str]


def read(name: str):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def load_story(path: Path) -> Story:
    data = json.loads(path.read_text(encoding="utf-8"))
    where = f"story {path.stem}"
    if data.get("id") != path.stem:
        raise ContentError(f"{where}: id must match the file name")
    if data.get("category") not in CATEGORIES:
        raise ContentError(f"{where}: unknown category {data.get('category')!r}")
    if data.get("ages") != "all":
        raise ContentError(f"{where}: curated stories are for all ages")
    paragraphs = data.get("paragraphs")
    if not isinstance(paragraphs, dict) or any(language not in paragraphs for language in REQUIRED):
        raise ContentError(f"{where}: needs English and Hinglish paragraphs")
    if unknown := sorted(set(paragraphs) - set(LANGUAGES)):
        raise ContentError(f"{where}: unsupported language {', '.join(unknown)}")
    title = localized(f"{where} title", data.get("title"), hindi=False)
    if set(title) != set(paragraphs):
        raise ContentError(f"{where}: titles and paragraphs cover different languages")
    counts = {language: len(items) for language, items in paragraphs.items()}
    if len(set(counts.values())) != 1:
        raise ContentError(f"{where}: translations have different paragraph counts {counts}")
    for language, items in paragraphs.items():
        if not 4 <= len(items) <= 16:
            raise ContentError(f"{where}: {language} needs 4 to 16 paragraphs")
        for index, text in enumerate(items):
            if not isinstance(text, str):
                raise ContentError(f"{where} paragraph {index + 1}: must be text")
            check_script(f"{where} paragraph {index + 1}", language, text)
    story = Story(data["id"], data["category"], data["ages"], title,
                  {language: tuple(items) for language, items in paragraphs.items()})
    if not STORY_WORDS[0] <= story.words("english") <= STORY_WORDS[1]:
        raise ContentError(f"{where}: English telling has {story.words('english')} words, outside {STORY_WORDS}")
    for language in story.languages:
        # A translation far shorter than the English is missing part of the story.
        if story.words(language) < story.words("english") * 0.7:
            raise ContentError(f"{where}: {language} telling looks incomplete")
    return story


def load_script(data: dict) -> Script:
    where = f"script {data.get('id')}"
    steps = tuple(Step(step["at"], localized(f"{where} step {index + 1}", step.get("text")))
                  for index, step in enumerate(data.get("steps", [])))
    script = Script(data["id"], data["theme"], data["base_seconds"], localized(f"{where} title", data.get("title")),
                    localized(f"{where} summary", data.get("summary")), steps)
    if len(steps) < 5:
        raise ContentError(f"{where}: needs at least 5 steps")
    if steps[0].at != 0:
        raise ContentError(f"{where}: the first step starts at 0")
    for minutes in SCRIPT_MINUTES:
        times = script.timeline(minutes)
        if any(later - earlier < MIN_STEP_GAP for earlier, later in zip(times, times[1:])):
            raise ContentError(f"{where}: steps closer than {MIN_STEP_GAP}s at {minutes} minutes")
        if minutes * 60 - times[-1] < MIN_STEP_GAP:
            raise ContentError(f"{where}: the last step leaves no time at {minutes} minutes")
    return script


@lru_cache
def stories() -> dict[str, Story]:
    loaded = [load_story(path) for path in sorted((ROOT / "stories").glob("*.json"))]
    for language in LANGUAGES:
        titles = [story.title[language].casefold() for story in loaded if language in story.title]
        if len(set(titles)) != len(titles):
            raise ContentError(f"stories: two have the same {language} title")
    return {story.id: story for story in loaded}


@lru_cache
def scripts() -> dict[str, Script]:
    loaded = [load_script(item) for item in read("relaxation.json")]
    if len({script.id for script in loaded}) != len(loaded):
        raise ContentError("relaxation scripts: duplicate id")
    return {script.id: script for script in loaded}


@lru_cache
def prompts() -> dict[str, Prompt]:
    loaded = [Prompt(item["id"], item["theme"], localized(f"prompt {item['id']}", item.get("text")))
              for item in read("prompts.json")]
    if len({prompt.id for prompt in loaded}) != len(loaded):
        raise ContentError("gratitude prompts: duplicate id")
    return {prompt.id: prompt for prompt in loaded}


@lru_cache
def cues() -> dict[str, dict[str, str]]:
    return {key: localized(f"cue {key}", value) for key, value in read("cues.json").items()}


def load_all() -> None:
    """Load and check every file. Startup calls this so bad content stops the app at once."""
    for loader in (stories, scripts, prompts, cues):
        loader()

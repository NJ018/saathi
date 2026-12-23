"""Bedtime stories written on request: what the writer is asked, how its answer is read and checked, and
how the reviewer's verdict is read. Pure functions; the service makes the calls and keeps the records.

Nothing a user types reaches either model. A request is a fixed theme, a fixed length, a language and,
optionally, a companion whose storytelling style colours the telling. No chat, diary entry, saved detail
or group conversation is read to personalise a story.
"""
import json
import re
from dataclasses import dataclass

from app.personas.registry import Character, load_prompt
from app.relax.catalog import STORY_LENGTHS, STORY_THEMES
from app.relax.content import ContentError, check_script, words

THEME_IDEAS = {
    "forest": "a quiet forest at dusk, with sleepy animals settling down for the night",
    "sea": "a calm sea and a small boat drifting gently under the stars",
    "moon": "the moon and the stars watching over a sleeping town",
    "rain": "a rainy evening indoors, warm and safe, with rain on the window",
    "garden": "a garden in the evening, with flowers closing and night flowers opening",
    "mountain": "a cosy hut in the mountains, with snow or mist outside",
    "train": "a gentle overnight train journey through the countryside",
    "animal-friend": "a kind animal who helps a friend feel calm before sleep",
}
LANGUAGE_NOTES = {
    "english": "Write in simple, warm English.",
    "hinglish": "Write in Roman Hinglish: Hindi written in English letters, with everyday English words where natural. "
                "Never use Devanagari.",
    "hindi": "Write in simple Hindi in Devanagari script only. Never use English letters.",
}
# The writer's telling may run a little outside the target before a rewrite is worth its cost.
SLACK = (0.8, 1.15)
PARAGRAPHS = (4, 12)
FORBIDDEN = re.compile(r"https?://|www\.|@\w|#{1,6}\s|\bas an ai\b|\blanguage model\b", re.IGNORECASE)
ACCEPT = re.compile(r"\W*accept\W*", re.IGNORECASE)
if set(THEME_IDEAS) != set(STORY_THEMES):
    raise RuntimeError("every story theme needs an idea for the writer")


@dataclass(frozen=True)
class Draft:
    title: str
    paragraphs: tuple[str, ...]

    def text(self) -> str:
        return "\n\n".join((self.title, *self.paragraphs))


class DraftError(ValueError):
    """The writer's answer can't be used as it is. The message names the problem, never the text."""


def style_of(character: Character | None) -> str:
    if character is None:
        return "A calm, gentle narrator."
    return (f"Told the way {character.name} ({character.role.lower()}) would tell a bedtime story: "
            f"{character.description} Keep it a story, not a conversation; {character.name} is the "
            "storyteller, not a character in it.")


def writer_request(theme: str, length: str, language: str, character: Character | None) -> tuple[str, str]:
    """(system prompt, request) for the writer. Every value comes from a fixed list."""
    low, high = STORY_LENGTHS[length]
    request = {"theme": THEME_IDEAS[theme], "words": f"{low} to {high}", "language": LANGUAGE_NOTES[language],
               "storyteller": style_of(character)}
    return load_prompt("relax_story"), json.dumps(request, ensure_ascii=False)


def parse(content: object) -> Draft:
    """The writer's JSON answer as a draft, or DraftError."""
    text = content if isinstance(content, str) else ""
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
    try:
        data = json.loads(text)
    except ValueError:
        raise DraftError("not JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("title"), str) or not isinstance(data.get("paragraphs"), list):
        raise DraftError("missing title or paragraphs")
    if not all(isinstance(item, str) for item in data["paragraphs"]):
        raise DraftError("paragraphs must be text")
    paragraphs = tuple(" ".join(item.split()) for item in data["paragraphs"] if item.strip())
    return Draft(" ".join(data["title"].split()), paragraphs)


def check(draft: Draft, language: str, length: str) -> Draft:
    """Checks that need no model: shape, length, script and obvious leftovers. Raises DraftError."""
    if not 2 <= len(draft.title) <= 80:
        raise DraftError("title length")
    if not PARAGRAPHS[0] <= len(draft.paragraphs) <= PARAGRAPHS[1]:
        raise DraftError("paragraph count")
    if any(len(item) > 1_500 for item in draft.paragraphs):
        raise DraftError("paragraph too long")
    low, high = STORY_LENGTHS[length]
    total = sum(words(item) for item in draft.paragraphs)
    if not low * SLACK[0] <= total <= high * SLACK[1]:
        raise DraftError("word count")
    for part in (draft.title, *draft.paragraphs):
        if FORBIDDEN.search(part):
            raise DraftError("link, handle, heading or assistant text")
        try:
            check_script("generated story", language, part)
        except ContentError:
            raise DraftError("wrong script for the language") from None
    return draft


def review_request(theme: str, language: str, draft: Draft) -> tuple[str, str]:
    """(policy, the whole story) for the reviewer. Nothing is cut: it judges every word that would be shown."""
    story = {"theme": THEME_IDEAS[theme], "language": language, "title": draft.title,
             "paragraphs": list(draft.paragraphs)}
    return load_prompt("relax_story_review"), json.dumps(story, ensure_ascii=False)


def accepted(answer: object) -> bool:
    """Only a plain ACCEPT passes. Anything else, including an empty or unexpected answer, rejects."""
    return isinstance(answer, str) and bool(ACCEPT.fullmatch(answer))

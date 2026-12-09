"""How each companion plays: a short description and a playing style.

Styles come from each character's own description in the persona registry, not
from gender. A style only weights choices a difficulty level already allows; on
Hard it chooses between equally optimal moves, so it never changes results.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class GamePersonality:
    traits: str
    style: str   # an engine style key; engines treat unknown styles as "balanced"


PERSONALITIES: dict[str, GamePersonality] = {
    "aarav": GamePersonality("Competitive, funny and playful", "attacking"),
    "meera": GamePersonality("Witty, expressive and spontaneous", "edges"),
    "arjun": GamePersonality("Strategic, confident and competitive", "corners"),
    "ananya": GamePersonality("Thoughtful, encouraging and a little teasing", "balanced"),
    "papa": GamePersonality("Patient and calculated", "centre"),
    "maa": GamePersonality("Warm, supportive and playful", "balanced"),
    "kabir": GamePersonality("Calm and analytical", "centre"),
    "aditya": GamePersonality("Playful and competitive", "attacking"),
    "kiara": GamePersonality("Expressive and affectionate", "edges"),
}


def personality(character: str) -> GamePersonality:
    return PERSONALITIES.get(character, GamePersonality("Friendly", "balanced"))

"""How each companion plays: a short description and a playing style.

Styles come from each character's own description in the persona registry, not
from gender. A style only weights choices a difficulty level already allows; on
Hard it chooses between equally optimal moves, so it never changes results. Each
character also has a Ludo style, which weighs attacking, safety and racing home
(app.games.ludo.strategies). No style affects dice or rules.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class GamePersonality:
    traits: str
    style: str   # an engine style key; engines treat unknown styles as "balanced"
    ludo: str = "steady"


PERSONALITIES: dict[str, GamePersonality] = {
    "aarav": GamePersonality("Competitive, funny and playful", "attacking", "hunter"),
    "meera": GamePersonality("Witty, expressive and spontaneous", "edges", "playful"),
    "arjun": GamePersonality("Strategic, confident and competitive", "corners", "rival"),
    "ananya": GamePersonality("Thoughtful, encouraging and a little teasing", "balanced", "protector"),
    "papa": GamePersonality("Patient and calculated", "centre", "finisher"),
    "maa": GamePersonality("Warm, supportive and playful", "balanced", "guardian"),
    "kabir": GamePersonality("Calm and analytical", "centre", "steady"),
    "aditya": GamePersonality("Playful and competitive", "attacking", "opportunist"),
    "kiara": GamePersonality("Expressive and affectionate", "edges", "adventurer"),
}


def personality(character: str) -> GamePersonality:
    return PERSONALITIES.get(character, GamePersonality("Friendly", "balanced"))


def style_for(character: str, game: str) -> str:
    """The character's playing style in this game."""
    item = personality(character)
    return item.ludo if game == "ludo" else item.style

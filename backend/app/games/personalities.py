"""How each companion plays: a short description and a playing style.

Styles come from each character's own description in the persona registry, not
from gender. A style only weights choices a difficulty level already allows; on
Hard it chooses between equally optimal moves, so it never changes results. Each
character also has a Ludo style, which weighs attacking, safety and racing home
(app.games.ludo.strategies), and a Chess style, which chooses among moves the engine
rates about equally (app.games.chess.strategies). No style affects dice or rules.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class GamePersonality:
    traits: str
    style: str   # an engine style key; engines treat unknown styles as "balanced"
    ludo: str = "steady"
    chess: str = "composed"


PERSONALITIES: dict[str, GamePersonality] = {
    "aarav": GamePersonality("Competitive, funny and playful", "attacking", "hunter", "attacker"),
    "meera": GamePersonality("Witty, expressive and spontaneous", "edges", "playful", "creative"),
    "arjun": GamePersonality("Strategic, confident and competitive", "corners", "rival", "tactician"),
    "ananya": GamePersonality("Thoughtful, encouraging and a little teasing", "balanced", "protector", "strategist"),
    "papa": GamePersonality("Patient and calculated", "centre", "finisher", "classical"),
    "maa": GamePersonality("Warm, supportive and playful", "balanced", "guardian", "guardian"),
    "kabir": GamePersonality("Calm and analytical", "centre", "steady", "composed"),
    "aditya": GamePersonality("Playful and competitive", "attacking", "opportunist", "challenger"),
    "kiara": GamePersonality("Expressive and affectionate", "edges", "adventurer", "wildcard"),
}


def personality(character: str) -> GamePersonality:
    return PERSONALITIES.get(character, GamePersonality("Friendly", "balanced"))


def style_for(character: str, game: str) -> str:
    """The character's playing style in this game."""
    item = personality(character)
    return {"ludo": item.ludo, "chess": item.chess}.get(game, item.style)

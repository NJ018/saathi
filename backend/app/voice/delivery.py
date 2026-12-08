"""Supported speech controls, based on text context estimates, never vocal biomarkers."""
import re
import unicodedata

from app.personas.registry import get_character


def voice_profile(persona, emotion="neutral", intensity=0.3, confidence=0.5):
    try:
        character = get_character(persona)
        stability, speed = character.voice_stability, character.voice_speed
    except KeyError:
        stability, speed = .60, 1.0
    strength = min(1.0, max(0.0, intensity)) if confidence >= .55 else 0.0
    if emotion in {"sadness", "loneliness", "anxiety", "disappointment", "anger", "frustration"}:
        stability += .10 * strength
        speed -= .07 * strength
    elif emotion in {"happiness", "excitement"}:
        stability -= .10 * strength
        speed += .06 * strength
    # Nonzero style exaggeration can increase latency on Multilingual v2.
    return {"stability": round(min(.9, max(.3, stability)), 2),
            "speed": round(min(1.1, max(.85, speed)), 2),
            "similarity_boost": .75, "style": 0.0, "use_speaker_boost": True}


def spoken_text(text):
    text = "".join(char for char in text if unicodedata.category(char) != "So" and char not in "\ufe0f\u200d")
    return re.sub(r"\s+", " ", text.replace("—", ", ").replace("**", "")).strip()

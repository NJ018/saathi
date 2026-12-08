from fastapi import APIRouter

from app.personas.registry import CHARACTERS, PERSONAS

router = APIRouter(prefix="/personas", tags=["personas"])


@router.get("")
def list_personas():
    return [
        {
            "key": category.key,
            "label": category.label,
            "description": category.description,
            "color": category.color,
            "adults_only": category.adults_only,
            "default_character": category.default_character,
            "characters": [
                {
                    "key": character.key,
                    "name": character.name,
                    "role": character.role,
                    "gender": character.gender,
                    "description": character.description,
                    "image": character.image,
                    "greetings": character.greetings,
                    "voice_enabled": character.voice_enabled,
                    "lounge_voices": character.lounge_voices,
                }
                for character in CHARACTERS.values() if character.category_key == category.key
            ],
        }
        for category in PERSONAS.values()
    ]

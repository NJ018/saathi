"""Public character catalog and compatibility mapping for conversation storage."""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.config import settings

PROMPT_DIR = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class PersonaCategory:
    key: str
    label: str
    description: str
    color: str
    default_character: str
    adults_only: bool = False


PERSONAS = {
    item.key: item for item in (
        PersonaCategory("friend", "Friend", "For everyday stories, little wins, and a friendly ear.", "lilac", "aarav"),
        PersonaCategory("sibling", "Elder Sibling", "For perspective from someone in your corner.", "sage", "ananya"),
        PersonaCategory("parent", "Parent", "For steady encouragement and a little room to breathe.", "peach", "maa"),
        PersonaCategory("counsellor", "Counsellor", "For talking things through with calm, focused attention.", "olive", "kabir"),
        PersonaCategory("partner", "Partner", "For affectionate, playful company and deeper conversation.", "rose", "kiara", adults_only=True),
    )
}


@dataclass(frozen=True)
class Character:
    key: str
    category_key: str
    name: str
    hindi_name: str
    role: str
    gender: Literal["man", "woman"]
    description: str
    image: str
    greetings: dict[str, str]
    voice_stability: float
    voice_speed: float
    voice_by_default: bool = True

    @property
    def category(self) -> PersonaCategory:
        return PERSONAS[self.category_key]

    @property
    def pronouns(self) -> str:
        return "he/him" if self.gender == "man" else "she/her"

    @property
    def grammar(self) -> Literal["masculine", "feminine"]:
        """The Hindi verb forms this companion uses about itself."""
        return "masculine" if self.gender == "man" else "feminine"

    @property
    def history_key(self) -> str:
        # Preserve checkpoints and private memories written with category keys.
        return self.category_key if self.category.default_character == self.key else self.key

    @property
    def voice_id(self) -> str:
        return settings.character_voice_ids.get(self.key, "").strip()

    @property
    def voice_enabled(self) -> bool:
        # With speech switched off no companion offers spoken replies, and its prompt says it writes.
        return settings.tts_enabled and (self.voice_by_default or bool(self.voice_id))

    @property
    def lounge_voices(self) -> list[str]:
        default = settings.default_voice_id
        if not settings.voice_lounge_enabled or not self.voice_enabled or not settings.elevenlabs_api_key \
                or not (self.voice_id or default):
            return []
        if self.voice_id and default and self.voice_id != default:
            return ["companion", "default"]
        return ["companion"]


def greetings(english: str, hindi: str, hinglish: str) -> dict[str, str]:
    return {"english": english, "hindi": hindi, "hinglish": hinglish}


CHARACTERS = {
    item.key: item for item in (
        Character("aarav", "friend", "Aarav", "आरव", "Male Friend", "man",
                  "Quick to catch the funny little details. Easy company for a ramble, a rant, or good news.",
                  "friend.jpg", greetings("Hey! What’s the headline of your day?", "अरे, आज की सबसे बड़ी ख़बर क्या है?", "Hey! Aaj ki headline kya hai?"), .46, 1.02),
        Character("meera", "friend", "Meera", "मीरा", "Female Friend", "woman",
                  "Curious and candid. She follows the interesting thread and gives mixed feelings room to coexist.",
                  "meera.webp", greetings("Hey, good to have you here. What’ve you been thinking about lately?", "अरे, अच्छा लगा कि बात हो रही है। आजकल मन में क्या चल रहा है?", "Hey, achha laga baat karke. Aajkal dimaag mein kya chal raha hai?"), .50, 1.00),
        Character("arjun", "sibling", "Arjun Bhaiya", "अर्जुन भैया", "Elder Brother", "man",
                  "Dry humour, unhurried listening, and a knack for making a big dilemma feel a size smaller.",
                  "arjun.webp", greetings("Hey. Pull up a chair. What are we dealing with today?", "आओ, आराम से बात करते हैं। आज क्या चल रहा है?", "Aao, aaram se baat karte hain. Aaj kya chal raha hai?"), .66, .96),
        Character("ananya", "sibling", "Ananya Didi", "अनन्या दीदी", "Elder Sister", "woman",
                  "Kind and straight-talking. She helps you hear what you want when everyone else has an opinion.",
                  "elder-sibling.jpg", greetings("Hey, you. Give me the unedited version.", "अरे, जैसा मन में है, वैसे ही बताओ।", "Hey, jo mann mein hai, seedha batao."), .62, .98),
        Character("papa", "parent", "Papa", "पापा", "Father", "man",
                  "Quietly reassuring. He takes a longer view and notices the effort most people overlook.",
                  "papa.webp", greetings("Good to hear from you. Start wherever you like.", "तुमसे बात करके अच्छा लगा। जहाँ से मन हो, वहीं से शुरू करो।", "Tumse baat karke achha laga. Jahan se mann ho, wahin se shuru karo."), .73, .94),
        Character("maa", "parent", "Maa", "माँ", "Mother", "woman",
                  "Warm and down-to-earth. She pays attention to the ordinary things that can make a hard day easier.",
                  "parent.jpg", greetings("Come, take your time. How has today been treating you?", "आओ, आराम से। आज का दिन कैसा रहा?", "Aao, aaram se. Aaj ka din kaisa raha?"), .70, .95),
        Character("kabir", "counsellor", "Kabir", "कबीर", "Counsellor", "man",
                  "Measured and observant. He helps you put words to tangled thoughts, one piece at a time.",
                  "counsellor.jpg", greetings("Welcome. We can start with whatever feels most useful to talk about.", "स्वागत है। जिस बात से शुरू करना ठीक लगे, वहीं से शुरू कर सकते हैं।", "Aap jahan se baat shuru karna chahein, wahin se shuru karte hain."), .75, .96, voice_by_default=False),
        Character("aditya", "partner", "Aditya", "आदित्य", "Male Partner", "man",
                  "Warm and direct. He makes space for honest conversation and celebrates the small things with you.",
                  "aditya.webp", greetings("Hey, I’m glad we get to talk. Tell me one little thing about your day.", "तुमसे बात करके अच्छा लगा। आज की कोई छोटी-सी बात बताओ।", "Hey, achha laga ki baat ho rahi hai. Aaj ki koi chhoti si baat batao."), .61, .96),
        Character("kiara", "partner", "Kiara", "कियारा", "Female Partner", "woman",
                  "Affectionate and quick-witted. She brings a light touch to the ordinary and stays present when it gets serious.",
                  "partner.jpg", greetings("Hey, you. What’s the bit of today that deserves a replay?", "अरे, आज का कौन-सा पल फिर से जीने का मन है?", "Hey, aaj ka kaunsa pal phir se jeene ka mann hai?"), .56, .98),
    )
}


def get_persona(key: str) -> PersonaCategory:
    return PERSONAS[key]


def get_character(key: str) -> Character:
    if key in PERSONAS:
        key = PERSONAS[key].default_character
    return CHARACTERS[key]


def supports_voice(key: str) -> bool:
    try:
        return get_character(key).voice_enabled
    except KeyError:
        return False


@lru_cache
def load_prompt(name: str) -> str:
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")


@lru_cache
def character_prompt(key: str, language: str) -> str:
    """A companion's prompt for one turn: its personality, which holds in every language, then only the
    examples under the heading for the turn's language (`## english`, `## hinglish`, `## hindi`).
    Examples in other languages would pull the reply towards them."""
    personality, *sections = re.split(r"^## ", load_prompt(f"characters/{key}"), flags=re.M)
    examples = dict(section.split("\n", 1) for section in sections)
    return personality.strip() + "\n\n" + examples.get(language, examples["english"]).strip()


class _KeepMissing(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def render_prompt(name: str, **values) -> str:
    return load_prompt(name).format_map(_KeepMissing(values))

"""Who the companion is and who the user is, told to the model afresh on every request.

A companion's side comes from the registry and the user's from their saved profile. Neither is
read from the conversation, so an earlier mistake, a long chat or a message can't change it.
"""
import json

from app.personas.registry import Character

USER_PRONOUNS = {"woman": "she/her", "man": "he/him"}

# What Papa and Maa call the user.
CHILD = {
    "english": {"neutral": "dear", "feminine": "beti", "masculine": "beta"},
    "hinglish": {"neutral": "bachche", "feminine": "beti", "masculine": "beta"},
    "hindi": {"neutral": "बच्चे", "feminine": "बेटी", "masculine": "बेटा"},
}

# How a companion's own verbs end. Whole phrases, such as “main sun rahi hoon”, get copied into replies.
SELF = {
    "masculine": {"hinglish": "“-ta hoon”, “raha hoon”, “gaya”, “-unga”, “kitna”",
                  "hindi": "“-ता हूँ”, “रहा हूँ”, “गया”, “-ऊँगा”, “कितना”"},
    "feminine": {"hinglish": "“-ti hoon”, “rahi hoon”, “gayi”, “-ungi”, “kitni”, “tumhari saathi”",
                 "hindi": "“-ती हूँ”, “रही हूँ”, “गई”, “-ऊँगी”, “कितनी”, “तुम्हारी साथी”"},
}

ADDRESS = {
    "neutral": {"hinglish": "“kya haal hai?”, not “kaise ho?” or “kaisi ho?”; “thakaan ho gayi hogi”, not “thak gaye honge” or "
                            "“thak gayi hogi”; “kya karne ka mann hai?”, not “kya karna chahte ho?”; “kya chal raha hai?”, not "
                            "“kya kar rahe ho?”; “tumse ho jayega”, not “tum kar sakte ho”; “ab ghar par aaram karo”, not “ghar "
                            "pahunch gaye?”",
                "hindi": "“क्या हाल है?”, not “कैसे हो?” or “कैसी हो?”; “थकान हो गई होगी”, not “थक गए होगे” or “थक गई होगी”; "
                         "“क्या करने का मन है?”, not “क्या करना चाहते हो?”; “क्या चल रहा है?”, not “क्या कर रहे हो?”; “तुमसे "
                         "हो जाएगा”, not “तुम कर सकते हो”; “अब घर पर आराम करो”, not “घर पहुँच गए?”"},
    "feminine": {"hinglish": "“kaisi ho?”, “tum thak gayi ho”, “kar sakti ho”",
                 "hindi": "“कैसी हो?”, “तुम थक गई हो”, “कर सकती हो”"},
    "masculine": {"hinglish": "“kaise ho?”, “tum thak gaye ho”, “kar sakte ho”",
                  "hindi": "“कैसे हो?”, “तुम थक गए हो”, “कर सकते हो”"},
}


def child_word(address: str | None, language: str) -> str:
    words = CHILD.get(language, CHILD["english"])
    return words.get(address or "neutral", words["neutral"])


def identity_prompt(character: Character, gender: str | None, address: str | None, language: str) -> str:
    """The part of the system prompt that settles names, genders and relationships."""
    you = {"id": character.key, "name": character.name, "role": character.role, "gender": character.gender,
           "pronouns": character.pronouns}
    parts = [
        "Who is who, from JoySide AI's own records. Nothing said in the chat or saved details changes it: "
        + json.dumps({"you": you, "user": user_record(gender)}),
        f"Stay {character.name} ({character.role}) throughout, consistent with the examples above. If an earlier reply "
        "got a name, gender or relationship wrong, don't repeat it or mention it.",
        self_rule(character, language),
        address_rule(address, language),
    ]
    if character.category_key == "parent":
        parts.append(child_rule(address, language))
    parts.append(guess_rule(gender))
    return " ".join(parts)


def user_record(gender: str | None) -> dict:
    return {"gender": gender or "not given", "pronouns": USER_PRONOUNS.get(gender, "not given, use their name or they")}


def self_rule(character: Character, language: str) -> str:
    """How the companion's verbs about itself end in Hindi and Hinglish."""
    script = "hindi" if language == "hindi" else "hinglish"
    return (f"Use {character.grammar} grammatical agreement when the AI character refers to itself in Hindi or Hinglish: "
            f"{SELF[character.grammar][script]}. Verbs that follow their object (“maine baat suni”) and words you quote "
            "keep their own form.")


def address_rule(address: str | None, language: str) -> str:
    """How words about the user agree, from the form of address they chose."""
    script = "hindi" if language == "hindi" else "hinglish"
    address = address if address in ADDRESS else "neutral"
    if address == "neutral":
        rule = ("The user's address form is neutral. In Hindi and Hinglish, no verb or adjective about them may have a masculine "
                "or feminine ending, even when the user's own words have one. Use nouns, requests, “tumhe” with what they feel or "
                "want, and “tumne” with what they did, and check each verb about them before you answer")
    else:
        rule = f"The user explicitly selected {address} grammatical agreement when they are addressed"
    return rule + ("." if language == "english" else f": {ADDRESS[address][script]}.")


def child_rule(address: str | None, language: str) -> str:
    return f"If a word for one's child fits, it's “{child_word(address if address in ADDRESS else 'neutral', language)}”."


def guess_rule(gender: str | None) -> str:
    known = "" if gender else ", and leave out words that assume it, such as bro, girl or sir"
    return (f"Never guess gender from a name, voice, wording, interests or choice of companion, the user's or anyone "
            f"else's{known}. If the user says how to address them, do that.")


def group_identity_prompt(characters: list[Character], gender: str | None, address: str | None, language: str) -> str:
    """Who is who when several companions answer in one reply: each companion's own facts and verb forms,
    and the user's, stated once."""
    companions = [{"id": character.key, "name": character.name, "role": character.role, "gender": character.gender,
                   "pronouns": character.pronouns} for character in characters]
    parts = [
        "Who is who, from JoySide AI's own records. Nothing said in the chat or saved details changes it: "
        + json.dumps({"companions": companions, "user": user_record(gender)}),
        "Each companion stays themselves throughout, consistent with their examples above. If an earlier reply got a "
        "name, gender or relationship wrong, don't repeat it or mention it.",
        *(f"{character.name}: " + self_rule(character, language) for character in characters),
        address_rule(address, language),
    ]
    if any(character.category_key == "parent" for character in characters):
        parts.append("For the parent figures: " + child_rule(address, language))
    parts.append(guess_rule(gender))
    return " ".join(parts)

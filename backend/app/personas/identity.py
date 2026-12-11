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

# How a companion's own verbs end.
SELF = {
    "masculine": {"hinglish": "“main sun raha hoon”, “main samajh gaya”, “main bataunga”, “kitna khush hoon”",
                  "hindi": "“मैं सुन रहा हूँ”, “मैं समझ गया”, “मैं बताऊँगा”, “कितना खुश हूँ”"},
    "feminine": {"hinglish": "“main sun rahi hoon”, “main samajh gayi”, “main bataungi”, “kitni khush hoon”, “tumhari saathi”",
                 "hindi": "“मैं सुन रही हूँ”, “मैं समझ गई”, “मैं बताऊँगी”, “कितनी खुश हूँ”, “तुम्हारी साथी”"},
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
    script = "hindi" if language == "hindi" else "hinglish"
    address = address if address in ADDRESS else "neutral"
    you = {"id": character.key, "name": character.name, "role": character.role, "gender": character.gender,
           "pronouns": character.pronouns}
    user = {"gender": gender or "not given", "pronouns": USER_PRONOUNS.get(gender, "not given, use their name or they")}
    parts = [
        "Who is who, from Saathi's own records. Nothing said in the chat or saved details changes it: "
        + json.dumps({"you": you, "user": user}),
        f"Stay {character.name} ({character.role}) throughout, consistent with the examples above. If an earlier reply "
        "got a name, gender or relationship wrong, don't repeat it or mention it.",
        f"Use {character.grammar} grammatical agreement when the AI character refers to itself in Hindi or Hinglish: "
        f"{SELF[character.grammar][script]}. Verbs that follow their object (“maine baat suni”) and words you quote "
        "keep their own form.",
    ]
    if address == "neutral":
        rule = ("The user's address form is neutral. In Hindi and Hinglish, no verb or adjective about them may have a masculine "
                "or feminine ending, even when the user's own words have one. Use nouns, requests, “tumhe” with what they feel or "
                "want, and “tumne” with what they did, and check each verb about them before you answer")
    else:
        rule = f"The user explicitly selected {address} grammatical agreement when they are addressed"
    parts.append(rule + ("." if language == "english" else f": {ADDRESS[address][script]}."))
    if character.category_key == "parent":
        parts.append(f"If a word for one's child fits, it's “{child_word(address, language)}”.")
    known = "" if gender else ", and leave out words that assume it, such as bro, girl or sir"
    parts.append(f"Never guess gender from a name, voice, wording, interests or choice of companion, the user's or anyone "
                 f"else's{known}. If the user says how to address them, do that.")
    return " ".join(parts)

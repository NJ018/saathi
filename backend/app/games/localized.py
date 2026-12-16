"""Bank text that can be written in two languages.

A text field of a bank record holds either plain text, as every record so far does, or the same text
in both content languages:

    "question": {"en": "Which would you rather keep?", "hinglish": "Tum kya rakhna chahoge?"}

Plain text is in the record's own language and comes back as it is whatever language is asked for, so
an untranslated Hinglish question is never passed off as English. A bilingual value needs non-empty
text under exactly "en" and "hinglish", and a record is either plain or bilingual throughout: banks
reject one translated only in part. Only text a player reads is ever bilingual. IDs, categories, flags,
attribute names, mode keys and which choice is right stay single values.

Content languages are the ones `content_language` (app.graph.context) returns, "english" and
"hinglish", and KEYS is the one mapping from those to the keys bank files use. Hindi has no key: a
Hindi preference becomes a content language through content_language first, which gives Hinglish.
Nothing here translates: text that wasn't written in a language has no wording in it.
"""
EN, HINGLISH = "en", "hinglish"
KEYS = {"english": EN, "hinglish": HINGLISH}      # content language -> key in a bank file
LANGUAGES = tuple(KEYS)                           # the content languages a bilingual value has
_NAMES = {key: language for language, key in KEYS.items()}


def content(language: str) -> str:
    """The content language `language` names: "english" or "hinglish", given either one or its bank key."""
    if language in KEYS:
        return language
    if language in _NAMES:
        return _NAMES[language]
    raise ValueError(f"bank text has no language {language!r}")


def key(language: str) -> str:
    """The bank file key for a content language ("en" for "english")."""
    return KEYS[content(language)]


def is_bilingual(value: object) -> bool:
    return isinstance(value, dict)


def problem(value: object) -> str | None:
    """Why `value` can't be bank text, or None. Reasons never quote the text."""
    if isinstance(value, str):
        return None if value.strip() else "empty text"
    if not isinstance(value, dict):
        return "not text"
    if missing := [found for found in _NAMES if found not in value]:
        return "no " + " or ".join(missing) + " wording"
    if len(value) != len(_NAMES):
        return "a language other than en and hinglish"
    if not all(isinstance(text, str) and text.strip() for text in value.values()):
        return "a wording is empty or not text"
    return None


def wordings(value: str | dict, own: str) -> dict[str, str]:
    """`value` by content language: both wordings of a bilingual value, or plain text under `own`, the
    language its record says it is written in."""
    if reason := problem(value):
        raise ValueError(reason)
    if isinstance(value, str):
        return {own: value}
    return {language: value[KEYS[language]] for language in LANGUAGES}


def resolve_localized_text(value: str | dict, language: str) -> str:
    """`value` in `language`: that wording of a bilingual value, or plain text as it is."""
    wanted = key(language)
    if reason := problem(value):
        raise ValueError(reason)
    return value if isinstance(value, str) else value[wanted]


def mixed(values: list) -> bool:
    """Whether some of a record's text is bilingual and some plain: a record translated only in part."""
    return len({is_bilingual(value) for value in values}) > 1

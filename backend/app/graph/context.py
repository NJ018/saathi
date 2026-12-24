"""Small, deterministic context helpers; no emotion inference from audio."""
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class GroupContext:
    """A conversation with several companions, as the one replying sees it.

    Built by app.services.group_talk from the server's record of who is taking part. `said_since`
    holds what other companions have already answered to the user's latest message.
    """

    activity: str
    people: tuple[dict, ...]            # everyone taking part: {"name", "who", "here_as"}
    name: str                           # the companion replying
    others: tuple[tuple[str, ...], ...] = ()    # how each other companion's name may be written
    away: tuple[str, ...] = ()          # companions the message mentions who aren't taking part
    earlier: str = ""                   # older lines, shortened
    meant_for: str = "everyone"         # "you", "everyone" or another companion's name
    said_since: tuple[dict, ...] = ()
    heard: tuple[str, ...] = ()         # companions who have said something in front of this one
    pronouns: tuple[tuple[str, str], ...] = ()  # (name, pronouns) of each other companion
    # What this companion is to do now, when the caller decides it (a Truth or Dare step). Written by the
    # server from its own records; anything a user wrote is quoted inside it as data. Replaces the closing
    # "you answer it" instruction.
    cue: str = ""


@dataclass(frozen=True)
class GameAction:
    """A game move proposed in the same reply, as a 20 Questions guesser or host makes one.

    The server writes `instruction` and decides what is acceptable through `review`, which sees the move's
    own keys and the reply; anything it refuses is written again, like any other reply the review rejects.
    The model only proposes: the game checks the move again before recording anything."""

    instruction: str = ""
    fields: tuple[str, ...] = ()        # extra JSON keys the reply carries, returned as the state's `game_action`
    keys: str = ""                      # how those keys read in the JSON contract
    review: Callable[[dict, str], str] | None = None    # (the move's keys, the reply) -> what's wrong, or ""
    asks: bool = False                  # the move is a question each time, so ending on one isn't a habit
    # A softer review, checked on the first try only, like repeated words: it never refuses a reply by itself,
    # though the retry it asks for uses the turn's one retry.
    style: Callable[[dict, str], str] | None = None


@dataclass(frozen=True)
class TurnContext:
    """Account data and consented notes for one invocation, outside graph checkpoints."""

    preferred_name: str = ""
    age_group: str | None = None
    preferred_language: str | None = None
    gender: str | None = None           # only if the user gave it
    hindi_address: str = "neutral"
    memory_consent: bool = False
    relevant_memories: tuple[dict, ...] = ()
    # Temporary (uncheckpointed) chats only: recent turns supplied by the user's
    # device as {"role": "user" | "assistant", "text": ...}. Untrusted context.
    transcript: tuple[dict, ...] = ()
    # Play Together chat only: a read-only match summary built by the server from
    # stored game data (app.services.games.game_context). Never user text.
    game: str = ""
    # Shared conversations only. `transcript` then also holds other companions' lines, under the
    # role "companion", so that they're never taken for this one's own replies.
    group: GroupContext | None = None
    # A Would You Rather choice: the two options as shown, A then B. The reply must then pick one in
    # `selected_option` and explain it, in the same request. Server data; a user's own options are quoted.
    choice: tuple[str, ...] = ()
    # The game that choice is made in, when it isn't Would You Rather (Love Talk). Server data.
    choice_game: str = ""
    # A game move made in the same reply (20 Questions). Server data; anything a user wrote is quoted in it.
    action: GameAction | None = None
    # The reply language when the caller has already settled it: a game's line, whose message may be the
    # game's own cue rather than anything the user said. Otherwise it comes from the user (reply_language).
    language: str | None = None
    # Relax Together only: the calm activity the user is in, written by the server (never user text).
    setting: str = ""
    # My Diary's and Mood Insights' Discuss only: the text the user chose and confirmed to share for this
    # conversation. User text, so the prompt quotes it as data. It is never stored or remembered.
    excerpt: str = ""
    # Where that text came from, in the server's words: "diary" or "mood" (a mood check-in).
    excerpt_kind: str = "diary"


def latest_user_text(state):
    return next((m.content for m in reversed(state.get("messages", [])) if m.type == "human"), "")


# The languages a reply can be in, which are also the values a profile's preference may hold. "hindi" means
# Devanagari and "hinglish" Roman script.
LANGUAGES = ("english", "hindi", "hinglish")
RECENT_MESSAGES = 6     # earlier user messages read when the latest one doesn't show a language

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LATIN_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")
# Quoted words are someone else's: "My mom said 'reply in Hindi'" asks for nothing.
QUOTED = re.compile(r"“[^”]*”|\"[^\"]*\"|‘[^’]*’(?!\w)|(?<!\w)'[^'\n]*'(?!\w)|`[^`]*`|«[^»]*»")

# Roman-script Hindi words that rarely occur in English sentences. Words that are also common English
# ("main", "me", "to", "the", "par", "do", "is", "us", "in", "so", "hi", "sun", "lag", "log", "mat", "are",
# "or", "din", "tab") are left out, as are names, places, food and kinship words ("chai", "Delhi", "nani"),
# which an English sentence uses as freely as a Hindi one.
ROMAN_HINDI = frozenset("""
yaar yar aaj kal abhi phir fir kabhi jab kab kahan kidhar idhar udhar yahan wahan waha yaha
mujhe mujhko mera meri mere tera teri tere tumhe tumhein tumko tumhara tumhari tumhare tum tu aap aapka aapki aapke
hum humein hume hamara hamari hamare humko unka unki unke uska uski uske usko unko isko woh wo vo yeh ye
kya kyun kyu kyon kaise kaisa kaisi kese kaun kitna kitni kitne
nahi nahin nhi nai bahut bohot bhot bohat bahot zyada jyada thoda thodi thode kuch koi sab sabko bas bilkul ekdum
hai hain hoon hun hu ho tha thi raha rahi rahe rha rhi rhe gaya gayi gaye gya hua hui hue maine tumne humne
karna karo karu karun karunga karungi karenge kar kr karke karta karti karte kiya kiye
lagta lagti lagte laga lagi chahiye chahta chahti chahte sakta sakti sakte pata matlab samajh samjha samjhi
batao bata bolo bol suno dekho chalo chal achha accha acha theek thik haan ji arre arey waise
wala wali wale apna apni apne dost ghar khana khushi dukh pareshan dimaag dil mann baat baatein kaam
ka ki ke ko se mein mai pe toh na bhi jo ab badhiya sahi shukriya
jaldi dono pasand zaroor zarur jaroor jarur aao aaoge aaogi aaunga aaungi
""".split())
# English words that a Hinglish sentence rarely needs: articles, pronouns, auxiliaries and the like.
ENGLISH_WORDS = frozenset("""
i i'm im i've i'll i'd you you're your yours we we're our they they're their them he she his her him
it it's its this that these those there here a an the and but if because than then also just only really very
of for with from at on in into about after before by am was were be been being have has had will would can could
should may might must don't dont didn't didnt can't cant won't isn't wasn't doesn't not what when where who why how
which some any every much many more most my
""".split())
# Replies that agree, react or greet in any language: on their own they don't show which one the user is in.
ACKNOWLEDGEMENTS = frozenset("""
ok okay okk okie k kk yes yeah yea yep yup ya no nope nah sure fine cool nice great good wow oh ohh ah oops
lol lmao rofl thanks thank thx ty welcome right true really alright hi hello hey bye haan haa han ha ji
achha accha acha theek thik yaar yar arre arey oho wah waah zaroor zarur jaroor jarur
""".split())
SOUNDS = re.compile(r"(?:h[aeiou]){2,}h?|h+m+|a+h+|o+h+|o+k+|lo+l", re.I)   # haha, hmmm, aah, okkk, lool

_NAMES = {"english": r"english|angrezi|angreji|इंग्लिश|अंग्रेज़ी|अंग्रेजी",
          "hinglish": r"hinglish|roman(?:\s+(?:hindi|script|letters))?|हिंग्लिश|रोमन",
          "hindi": r"hindi|devanagari|हिंदी|हिन्दी|देवनागरी"}
_LANGUAGE = (r"(?<![\wऀ-ॿ])(?:" + "|".join(f"(?P<{name}>{words})" for name, words in _NAMES.items())
             + r")(?![\wऀ-ॿ])")
# "Please reply in English", "Can we talk in Hinglish?", "switch to English": a request, not a mention, so it
# starts a sentence or follows words that ask. "I watched a Hindi movie" and "I speak Hindi at home" don't ask.
_ASKING = (r"(?:^|[,.;:!?]\s*|\b(?:please|pls|plz|kindly|just|only|now|ok|okay|start|let'?s|let\s+us"
           r"|(?:can|could|will|would|shall|should)\s+(?:you|u|we)(?:\s+please)?"
           r"|(?:i\s+want|i'?d\s+like|i\s+would\s+like)\s+(?:you|u)\s+to|you\s+(?:should|must|can))\s+)")
_VERB = (r"(?:reply|respond|answer|talk|speak|write|chat|text|type|continue|switch|change|explain|tell\s+me"
         r"|say\s+(?:it|that|this|everything)|keep\s+(?:it|talking|going)|stick|go|use)")
ASKED_IN_ENGLISH = re.compile(
    rf"{_ASKING}{_VERB}\b(?:(?:\s+\S+){{0,3}}?\s+(?:in|into|to|with|using))?\s+(?:only\s+)?{_LANGUAGE}", re.I)
ASKED_POLITELY = re.compile(rf"\b(?:in\s+)?{_LANGUAGE}\s+(?:please|pls|plz)\b", re.I)    # "Hindi please"
# "Hinglish mein baat karo", "Hindi me bolo", "हिंदी में जवाब दो": the language, "in", then a request.
ASKED_IN_HINDI = re.compile(
    rf"{_LANGUAGE}\s+(?:mein|me|mai|mei|main|में)(?:\s+\S+){{0,2}}?\s+"
    r"(?:bol(?:o|iye|ein|en|na\s+(?:hai|padega)|\s+(?:na|do|sakte|sakti))|bol(?=\W*$)"
    r"|baat\s+(?:karo|kariye|kijiye|karein|karen|karenge|karte\s+hain|kar\s+(?:na|lo|sakte|sakti))|baat\s+kar(?=\W*$)"
    r"|(?:jawab|javab)\s+(?:do|dena|dijiye|dein|de)|reply\s+(?:karo|kariye|kijiye|karna|do|dena)|reply\s+kar(?=\W*$)"
    r"|likh(?:o|iye|na\s+hai|\s+(?:do|na))|samjha(?:o|iye|\s+do)|bata(?:o|iye|\s+do|\s+na)|bata(?=\W*$)"
    r"|kaho|kahiye|chat\s+(?:karo|kariye)|बोलो|बोलिए|बोलिये|बात\s+(?:करो|कीजिए|करिए|करें|करते\s+हैं)"
    r"|जवाब\s+(?:दो|दीजिए|दें)|लिखो|लिखिए|बताओ|बताइए|समझाओ|समझाइए|कहो|कहिए)(?![\wऀ-ॿ])", re.I)
# The message is only the language: "English please", "In Hindi?", "Hinglish mein".
ASKED_ALONE = re.compile(
    r"^\W*(?:(?:ok|okay|please|pls|plz|now|only|just|in|from\s+now\s+on)\W+)*" + _LANGUAGE
    + r"(?:\W+(?:please|pls|plz|only|now|ok|na|yaar|ji|mein|me|में))*\W*$", re.I)
# A question about a word or a translation names a language without asking to switch to it.
ABOUT_WORDS = re.compile(
    r"\b(?:mean|means|meaning|meant|translat\w*|word\s+for|called|spell\w*|pronounc\w*|matlab)\b"
    r"|\bhow\s+(?:do|would|can|should|does|to)\s+(?:\w+\s+)?say\b|\bkaise\s+(?:kehte|bolte|likhte)\b|मतलब|अर्थ", re.I)


def own_words(text: str) -> str:
    """The text without anything in quotes, unless that leaves nothing."""
    return QUOTED.sub(" ", text).strip() or text


def known_preference(value: str | None) -> str | None:
    """A stored language preference as one of LANGUAGES, or None when it is missing or unknown."""
    value = value.strip().lower() if isinstance(value, str) else None
    return value if value in LANGUAGES else None


def content_language(preferred_language: str | None) -> str:
    """The language of game content (questions, options and instructions) for an account's preference.

    English stays English, and Hindi and Hinglish both get Roman Hinglish; a missing or unknown preference
    gets English. Unlike reply_language it never reads messages, so a game's text stays the same while the
    table talks in another language. Truth or Dare's prompts, Would You Rather's questions, 20 Questions'
    display names and Quiz Battle's questions use it."""
    return "hinglish" if known_preference(preferred_language) in ("hindi", "hinglish") else "english"


def requested_language(text: str) -> str | None:
    """The language the message explicitly asks for ("Please reply in English", "Hinglish mein baat karo",
    "हिंदी में जवाब दो"), or None. Quoted words, mentions ("a Hindi movie") and questions about words ("How do
    you say thank you in Hindi?") ask for nothing."""
    own = own_words(text)
    match = (ASKED_IN_HINDI.search(own) or ASKED_ALONE.search(own) or ASKED_POLITELY.search(own)
             or (None if ABOUT_WORDS.search(own) else ASKED_IN_ENGLISH.search(own)))
    return next(name for name in _NAMES if match.group(name)) if match else None


def says_little(text: str) -> bool:
    """True when a message is too slight to show a language: no words ("😂", "👍"), only acknowledgements in
    any language ("ok", "Haan", "hmm", "ok yaar", "Really?"), or a word or two with nothing Hindi in them
    ("Nice one", "Thank you"). Devanagari always shows one, and so does a Hindi word that isn't just an
    acknowledgement ("Thik hai", "Kya?")."""
    if DEVANAGARI.search(text):
        return False
    words = [word.casefold().replace("’", "'") for word in LATIN_WORD.findall(text)]
    if all(word in ACKNOWLEDGEMENTS or SOUNDS.fullmatch(word) for word in words):
        return True
    return len(words) <= 2 and not any(word in ROMAN_HINDI for word in words)


def detected_language(text: str) -> str | None:
    """The language a message is written in, from its own words, or None when it shows none.

    Devanagari is Hindi. Roman script is Hinglish when its Hindi words outnumber its English function words
    (or match them, two or more each), and English when it has English function words; a Hindi word or two in
    an English sentence ("I'm so tired yaar") leaves it English. Quoted words don't count."""
    own = own_words(text)
    if DEVANAGARI.search(own):
        return "hindi"
    words = [word.casefold().replace("’", "'") for word in LATIN_WORD.findall(own)]
    hindi = sum(word in ROMAN_HINDI for word in words)
    english = sum(word in ENGLISH_WORDS for word in words)
    if hindi > english or (hindi >= 2 and hindi == english):
        return "hinglish"
    return "english" if english else None


def language_hint(text):
    """The language a text looks to be in, English when nothing shows. Any Devanagari counts as Hindi, as
    the evaluations' script checks expect."""
    if DEVANAGARI.search(text):
        return "hindi"
    return detected_language(text) or "english"


def carries_little_language(text: str) -> bool:
    """True for replies such as "ok", "hmm", "😂" or a name, which don't establish a language."""
    return len(re.findall(r"[A-Za-zऀ-ॿ']+", text)) <= 2


def reply_language(text: str, preferred_language: str | None = None, previous: tuple[str, ...] | list[str] = ()) -> str:
    """The language to reply in, following the user.

    1. An explicit request in the latest message ("Please reply in English").
    2. The language the latest message is written in.
    3. When it shows none ("ok", "😂"), the most recent earlier user message that does, by request or by its
       words, among the last RECENT_MESSAGES. Only the user's messages count, so a reply in the wrong
       language can't carry on by itself.
    4. The profile's preference, then English.

    A request lasts only as long as later messages show no language of their own, and it never changes the
    saved preference."""
    for said in (text, *reversed(list(previous)[-RECENT_MESSAGES:])):
        if language := requested_language(said):
            return language
        if not says_little(said) and (language := detected_language(said)):
            return language
    return known_preference(preferred_language) or "english"


def previous_user_texts(state, context: "TurnContext | None" = None) -> list[str]:
    """Earlier user messages in this conversation, oldest first, excluding the latest."""
    humans = [m.content for m in state.get("messages", []) if m.type == "human" and isinstance(m.content, str)]
    earlier = [item["text"] for item in (context.transcript if context else ()) if item.get("role") == "user"]
    return [*earlier, *humans[:-1]]


def previous_replies(state, context: "TurnContext | None" = None) -> list[str]:
    """Earlier companion replies, oldest first, from the checkpoint or a temporary chat's transcript."""
    replies = [m.content for m in state.get("messages", []) if m.type == "ai" and isinstance(m.content, str)]
    if not replies and context:
        replies = [item["text"] for item in context.transcript if item.get("role") == "assistant"]
    return replies


def turn_language(state, context: "TurnContext | None" = None) -> str:
    """The one reply language for this turn, used by the prompt, the review, the safety reply and the
    fallback alike, so retries and stand-ins agree with the reply they replace."""
    context = context or TurnContext()
    if context.language in LANGUAGES:
        return context.language
    return reply_language(latest_user_text(state), context.preferred_language, previous_user_texts(state, context))


def explicit_intent(text):
    if re.search(r"(?:just (?:listen|vent)|(?:no|don't want|do not want) (?:any )?advice|not looking for (?:advice|solutions)|bas.{0,20}(?:sun|vent)|sirf.{0,20}sun|बस.{0,15}सुन|सलाह नहीं)", text, re.I):
        return "venting"
    if re.search(r"(?:what should i do|(?:give|need|want).{0,15}advice|help me (?:decide|plan)|suggest.{0,15}(?:step|way)|kya (?:karu|karoon|karun)|क्या करूँ|सलाह दो)", text, re.I):
        return "advice"
    return None


def recent_messages(state):
    recent = []
    remaining = settings.history_char_budget
    for message in reversed(state.get("messages", [])[-settings.history_message_limit:]):
        content = message.content if isinstance(message.content, str) else ""
        if not content or remaining <= 0:
            continue
        if len(content) > remaining:
            if not recent:
                recent.append(message.model_copy(update={"content": content[-remaining:]}))
            break
        recent.append(message)
        remaining -= len(content)
    return list(reversed(recent))

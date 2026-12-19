"""Who may answer a Group Chats message, decided by plain rules before any model call.

The rules pick a small set of candidates; the one model request then chooses which of them actually
reply, in what order, within the limit (app.graph.group_chat), and the server checks every reply's
speaker against this set. Names, nicknames, @mentions, follow-ups and quietest-first ordering come from
app.services.group_talk, which Play Together's table talk also uses; this module adds topic relevance
and the reply limits. It stores nothing and calls nothing.
"""
import re
from dataclasses import dataclass

from app.graph.context import QUOTED
from app.graph.nodes.safety import looks_like_crisis
from app.personas.registry import CHARACTERS
from app.services import group_talk
from app.services.group_talk import EVERYONE, USER, Group

# @Maa, @Ananya, @Bhaiya: not an email address (a word character before the @) or a quoted example.
MENTION = re.compile(r"(?<![\w@.+-])@([^\W\d_][\w-]*)")
CODE = re.compile(r"`[^`]*`")


@dataclass(frozen=True)
class Candidates:
    required: tuple[str, ...]       # spoken to directly: they answer, in this order
    optional: tuple[str, ...]       # may also answer, if it adds something
    not_asked: tuple[str, ...] = ()  # spoken to, but over the reply limit
    to: str = EVERYONE              # who the message is for: a companion's key, or everyone
    most: int = 3                   # replies allowed for this message
    serious: bool = False           # the user may be in distress: one gentle reply
    everyone: bool = False          # the user spoke to the whole group

    @property
    def keys(self) -> tuple[str, ...]:
        return (*self.required, *self.optional)


def handles(key: str) -> set[str]:
    """What an @mention of a companion may say: its first name, its whole name run together, its Hindi
    name or a nickname, ignoring case."""
    character = CHARACTERS[key]
    forms = {character.name.split()[0], character.name.replace(" ", ""), character.hindi_name.split()[0],
             *group_talk.NICKNAMES.get(key, ())}
    return {form.casefold() for form in forms}


def unquoted(text: str) -> str:
    return QUOTED.sub(" ", CODE.sub(" ", text))


def mentions(text: str, members: tuple[str, ...]) -> tuple[str, ...]:
    """Members @mentioned in the message, in the order written. Quoted text, code and email addresses
    don't count, and nobody outside the group can be mentioned into it."""
    lookup = {form: key for key in members for form in handles(key)}
    found = [lookup.get(match.group(1).casefold()) for match in MENTION.finditer(unquoted(text))]
    return tuple(dict.fromkeys(key for key in found if key))


# What a message is about, and who it tends to suit. Weights add up across topics; they shape the
# candidates, never decide alone, and the model may still leave a candidate out.
TOPICS: dict[str, tuple[frozenset[str], dict[str, int]]] = {
    "work": (frozenset("""job jobs career interview interviews resume cv office boss manager salary promotion
             internship placement placements college university exam exams test study studies studying course degree
             project deadline deadlines naukri padhai kaam pariksha नौकरी पढ़ाई परीक्षा इंटरव्यू ऑफिस""".split()),
             {"kabir": 3, "arjun": 3, "papa": 1, "ananya": 1}),
    "feelings": (frozenset("""sad tired exhausted lonely alone upset cry crying cried anxious anxiety stressed stress
                 worried worry scared hurt heartbroken overwhelmed low down drained udaas thak thaka thaki thakaan
                 pareshan dukh tension rona akela akeli उदास थका थकी परेशान दुख तनाव अकेला अकेली""".split()),
                 {"maa": 3, "meera": 2, "kabir": 2, "ananya": 2, "papa": 1, "kiara": 2, "aditya": 2}),
    "plans": (frozenset("""weekend saturday sunday movie movies film party plan plans trip travel outing food eat
              dinner game games fun bored music concert hangout chill shopping ghoomna ghumne ghoomne picnic
              घूमना घूमने फिल्म पार्टी""".split()),
              {"aarav": 3, "meera": 2, "ananya": 2, "kiara": 1, "aditya": 1}),
    "home": (frozenset("""home ghar family cook cooking khana health sleep diet sick ill ghar ka घर खाना तबियत""".split()),
             {"maa": 2, "papa": 2, "ananya": 1, "arjun": 1}),
    "money": (frozenset("""money budget savings save loan rent invest investment paisa paise kharcha emi पैसा पैसे
              खर्चा""".split()), {"papa": 3, "arjun": 2, "kabir": 1}),
    "deciding": (frozenset("""decide decision choose choice confused advice suggest suggestion should dilemma option
                 options samajh faisla सलाह फैसला""".split()),
                 {"kabir": 2, "arjun": 2, "ananya": 2, "papa": 1}),
    "love": (frozenset("""crush date dating relationship love romantic romance pyaar pyar प्यार""".split()),
             {"kiara": 3, "aditya": 3, "meera": 1, "ananya": 1}),
}
WORDS = re.compile(r"[\wऀ-ॿ]+")


def relevance(text: str, key: str) -> int:
    said = {word.casefold() for word in WORDS.findall(text)}
    return sum(weights.get(key, 0) for words, weights in TOPICS.values() if said & words)


def ranked(text: str, group: Group) -> list[str]:
    """Members, most relevant first; among equals, whoever has said least lately, then the group's order."""
    quiet = {key: index for index, key in enumerate(group_talk._quietest_first(group.members, group.lines))}
    return sorted(group.keys, key=lambda key: (-relevance(text, key), quiet[key]))


def recently_serious(group: Group, safety_shown: bool) -> bool:
    return safety_shown or any(line.speaker == USER and looks_like_crisis(line.text) for line in group.lines)


def choose(text: str, group: Group, *, most: int, everyone_most: int, safety_shown: bool = False) -> Candidates:
    """The candidates for one message. A companion spoken to by name or @mention answers, in the order
    written, and nobody else does unless the message names them too; past the limit they are listed as
    not asked rather than ignored. A message to everyone
    considers up to `everyone_most` of them. Otherwise up to `most` relevant members are offered and the
    model picks one or two. After a crisis message, or one that looks like it, one companion answers."""
    plain = unquoted(text)
    address = group_talk.addressed(plain, group.members)
    spoken_to = tuple(dict.fromkeys((*mentions(text, group.keys), *address.to)))
    serious = looks_like_crisis(text) or recently_serious(group, safety_shown)
    limit = 1 if serious else most
    order = ranked(plain, group)
    if spoken_to:
        # Only those spoken to answer, unless the message also brings someone else up by name.
        required, not_asked = spoken_to[:limit], spoken_to[limit:]
        extra = [key for key in address.named if key not in spoken_to]
        optional = tuple(extra[:1]) if len(required) < limit and not not_asked else ()
        to = required[0] if len(spoken_to) == 1 else EVERYONE
        return Candidates(required, optional, not_asked, to, limit, serious)
    if address.everyone:
        return Candidates((), tuple(order[:everyone_most]), (), EVERYONE, limit, serious, everyone=True)
    if not address.named and group_talk._answers_last_speaker(text, group.lines):
        last = group.lines[-1].speaker
        extra = [key for key in order if key != last]
        return Candidates((last,), () if serious else tuple(extra[:1]), (), last, limit, serious)
    named = [key for key in address.named if key in group.keys]
    picks = list(dict.fromkeys((*named, *order)))
    return Candidates((), tuple(picks[:max(2, limit) if not serious else 2]), (), EVERYONE, limit, serious)

"""Conversations the user shares with several companions: who is spoken to, who answers, when to stop.

Everything here is plain rules. Each reply still comes from the ordinary chat graph, one companion at
a time, so every companion keeps its own persona prompt, safety check and review.

It knows nothing about games, stores nothing and never reads private chats. The caller checks who is
taking part, hands over what has been said, and supplies `speak`, which gets one companion's reply.
Play Together's table talk is the only caller today (app.api.games).
"""
import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.core.logging import log_event
from app.graph.context import GroupContext, carries_little_language
from app.graph.nodes.safety import looks_like_crisis
from app.personas.registry import CHARACTERS

logger = logging.getLogger(__name__)

USER, EVERYONE = "user", "everyone"
THE_USER = "the user"


@dataclass(frozen=True)
class Member:
    """A companion taking part."""

    key: str
    name: str
    role: str
    note: str = ""      # what they're doing here, such as the colour they play


@dataclass(frozen=True)
class Line:
    """One thing said where everyone could read it."""

    speaker: str                # a member's key, or USER
    text: str
    to: str | None = None       # a member's key, or EVERYONE
    reaction: bool = False      # an automatic remark about the activity, not an answer to anyone


@dataclass(frozen=True)
class Reply:
    speaker: str
    text: str
    crisis: bool = False
    ends: bool = False          # nobody else should add to it


@dataclass(frozen=True)
class Limits:
    replies: int = 3            # companions answering one message, all told
    follow_ups: int = 1         # of those, how many may join in without being asked
    cooldown: int = 1           # messages answered by one companion before another joins in unasked
    seconds: float = 10         # how long the replies after the first may take altogether
    context_chars: int = 4_000  # earlier conversation quoted in full


@dataclass(frozen=True)
class Group:
    """A shared conversation, scoped by its caller to one account and one session."""

    activity: str
    members: tuple[Member, ...]     # from the server's records, never from the client
    lines: tuple[Line, ...] = ()    # oldest first
    user_name: str = ""
    user_note: str = ""

    def member(self, key: str) -> Member:
        return next(member for member in self.members if member.key == key)

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(member.key for member in self.members)

    def label(self, speaker: str | None) -> str:
        if speaker in (USER, None):
            return THE_USER
        return EVERYONE if speaker == EVERYONE else self.member(speaker).name


# --- Who is being spoken to -----------------------------------------------------------

# What people call each companion, besides the name it goes by here.
NICKNAMES = {
    "aarav": ("आरव",),
    "meera": ("mira", "मीरा"),
    "arjun": ("bhaiya", "अर्जुन भैया", "अर्जुन", "भैया"),
    "ananya": ("didi", "अनन्या दीदी", "अनन्या", "दीदी"),
    "papa": ("dad", "पापा"),
    "maa": ("mom", "mum", "mummy", "माँ", "मां"),
    "kabir": ("कबीर",),
    "aditya": ("आदित्य",),
    "kiara": ("कियारा",),
}
# Devanagari vowel signs aren't word characters to `re`, so they are listed.
WORD = re.compile(r"[\wऀ-ॿ]+(?:['’]\w+)?")
SENTENCE = re.compile(r"[^.!?।\n]+[.!?।\n]*")
GROUP = re.compile(
    r"(?<![\wऀ-ॿ])(?:every(?:one|body)|y['’]?all|(?:you|all of|both of) (?:all|guys|two|three|both|you|us)|guys|"
    r"sab (?:log|bolo|batao|suno)|(?:tum|aap) (?:sab|dono)|sabhi|(?:तुम|आप) (?:सब|दोनों)|सब लोग|सभी)(?![\wऀ-ॿ])", re.I)


def words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Words that can come before a name being called out: "ok so Kiara, ...".
OPENERS = words("hi hii hello helo hey heyy yo ok okay so and but oh ah wow haha lol well yes yeah no nope thanks thank you "
                "sorry dear listen wait look come arre are arey oye suno sun namaste haan han nahi acha accha achha chalo "
                "अरे सुनो नमस्ते हाय हाँ हां नहीं अच्छा चलो")
GREETINGS = words("hi hii hello helo hey heyy yo thanks thank sorry welcome namaste नमस्ते हाय")
CHEERS = GREETINGS | words("well nice good great congrats congratulations bye shabash wah bravo lovely go come वाह शाबाश")
YOU = words("you u ur your yours yourself tum tu tera teri tere tujhe tumhara tumhari tumhare tumhe tumhein tumko tumne aap "
            "aapka aapki aapke aapko aapne तुम तू तेरा तेरी तुम्हारा तुम्हारी तुम्हें तुमने आप आपका आपकी आपको आपने")
# After a name these ask something of that person: "Kiara what do you think".
ASKS = CHEERS | words("what how why where when which who tell please pls look listen wait stop roll watch hurry i kya kaise "
                      "kaisi kaisa kyun kyu kab kahan batao bolo suno dekho chalo jaldi mujhe main क्या कैसे कैसी क्यों कहाँ "
                      "बताओ बोलो सुनो देखो मुझे")
# After a name these usually say something about that person, unless "you" comes next: "Kiara will win", "Kiara will you play".
VERBS = words("is isn was wasn has hasn had will won would wouldn can could couldn should may might does doesn did didn do have are")
ABOUT = words("s said says thinks wins lost got just never always also too looks seems rolled moved captured played plays keeps "
              "bhi ko ne ka ki ke se hai hi to toh jeet jeeti jeeta gayi gaya को ने का की के से है भी तो")
JOINERS = words("and aur or ya और या")
LINKS = words("to for with about of from by than like and or beat beating capturing captured")     # "playing with Kiara"
SOMEONE_ELSES = words("my our his her their meri mere mera hamari hamare uski uske मेरी मेरे")    # "my mom"


@dataclass(frozen=True)
class Address:
    to: tuple[str, ...] = ()        # companions spoken to by name, in order
    everyone: bool = False          # "you all", "guys"
    named: tuple[str, ...] = ()     # companions only talked about


@dataclass(frozen=True)
class _Word:
    text: str
    owns: bool      # "Kiara's"
    before: str     # the punctuation between this word and the one before
    after: str


def _split(sentence: str) -> list[_Word]:
    found = list(WORD.finditer(sentence))
    result = []
    for index, match in enumerate(found):
        base, _, ending = match.group().casefold().replace("’", "'").partition("'")
        start = found[index - 1].end() if index else 0
        end = found[index + 1].start() if index + 1 < len(found) else len(sentence)
        result.append(_Word(base, ending == "s", sentence[start:match.start()], sentence[match.end():end]))
    return result


def _names(sentence: list[_Word], called: dict[tuple[str, ...], str]) -> list[tuple[int, int, str]]:
    """Every name in the sentence as (start, end, key), taking the longest match."""
    found, index, longest = [], 0, max(map(len, called))
    while index < len(sentence):
        for size in range(min(longest, len(sentence) - index), 0, -1):
            key = called.get(tuple(word.text for word in sentence[index:index + size]))
            if key and not (index and sentence[index - 1].text in SOMEONE_ELSES):
                found.append((index, index + size, key))
                index += size
                break
        else:
            index += 1
    return found


def _called_out(sentence: list[_Word], start: int, end: int, opens: bool, names: set[int]) -> bool:
    """Whether the name at [start, end) is being spoken to, rather than about."""
    last, following = sentence[end - 1], sentence[end:]
    if sentence[start].before.endswith("@"):
        return True
    if last.owns:
        return False
    pause = not following or bool(re.match(r"\s*[,:;!?.…—-]", last.after))
    if opens:
        if pause or any(word.text in GREETINGS for word in sentence[:start]):
            return True
        next_word = following[0].text
        if next_word in VERBS:
            return len(following) > 1 and following[1].text in YOU
        return next_word not in ABOUT and (next_word in ASKS or any(word.text in YOU for word in following))
    before = sentence[start - 1]
    if pause and before.text in YOU:
        return True     # "How about you Kiara?"
    if "," in sentence[start].before:
        # "What do you think, Kiara?" but not "I'm playing with Aarav, Kiara and Maa".
        return pause and start - 1 not in names
    return not following and len(sentence) <= 5 and sentence[0].text in CHEERS and before.text not in LINKS


def addressed(text: str, members: tuple[Member, ...]) -> Address:
    """Who the message speaks to by name, whether it speaks to everyone, and who else it mentions.

    "Hi Kiara" speaks to Kiara. "Aarav, do you think Kiara will win?" speaks to Aarav, about Kiara.
    """
    called = {tuple(name.casefold().split()): member.key for member in members
              for name in (member.name, member.name.split()[0], *NICKNAMES.get(member.key, ()))}
    to, named = [], []
    for part in SENTENCE.findall(text):
        sentence = _split(part)
        names = _names(sentence, called)
        taken = {index for start, end, _ in names for index in range(start, end)}
        spoken_to: list[str] = []
        waiting: list[str] = []     # "Aarav and Kiara, ...": decided by the last name in the list
        edge = 0                    # everything before this is an opener or a name being called out
        for start, end, key in names:
            opens = start >= edge and all(word.text in OPENERS | JOINERS for word in sentence[edge:start])
            joined = (opens and end + 1 < len(sentence) and sentence[end].text in JOINERS and end + 1 in taken)
            if joined:
                waiting.append(key)
                edge = end
            elif _called_out(sentence, start, end, opens, taken):
                spoken_to += [*waiting, key]
                waiting = []
                edge = end if opens else edge
            else:
                named += [*waiting, key]
                waiting = []
        to += spoken_to
    unique = tuple(dict.fromkeys(to))
    return Address(unique, bool(GROUP.search(text)), tuple(key for key in dict.fromkeys(named) if key not in unique))


def absentees(text: str, members: tuple[Member, ...]) -> tuple[str, ...]:
    """Names of companions the message mentions who aren't taking part."""
    here = {member.key for member in members}
    others = tuple(Member(key, character.name, "") for key, character in CHARACTERS.items() if key not in here)
    found = addressed(text, others) if others else Address()
    return tuple(CHARACTERS[key].name for key in (*found.to, *found.named))


# --- Who answers ------------------------------------------------------------------------

@dataclass(frozen=True)
class Plan:
    speakers: tuple[str, ...]       # who answers, in order
    to: str                         # who the message was for: a key, or EVERYONE
    address: Address = field(default_factory=Address)


# A short message that picks up what someone just said.
PICKS_UP = words("why really how what no nope yes yeah yep haha hahaha lol same true sure never exactly kyun kyu sach accha "
                 "acha nahi haan क्यों सच नहीं हाँ हां")


def _answers_last_speaker(text: str, lines: tuple[Line, ...]) -> bool:
    if not lines or lines[-1].speaker == USER:
        return False
    said = [word.text for word in _split(text)]
    if lines[-1].text.rstrip().endswith("?"):
        return True
    return len(said) <= 8 and bool(said) and (said[0] in PICKS_UP or any(word in YOU for word in said))


def _quietest_first(members: tuple[Member, ...], lines: tuple[Line, ...]) -> list[str]:
    """Those who have gone longest without answering come first."""
    spoke = {line.speaker: index for index, line in enumerate(lines) if not line.reaction}
    return sorted((member.key for member in members), key=lambda key: spoke.get(key, -1))


def plan(text: str, group: Group, selected: str | None, limits: Limits) -> Plan:
    """Who answers, before anyone has. A name in the message counts for more than the one selected."""
    address = addressed(text, group.members)
    if address.to:
        to = address.to[0] if len(address.to) == 1 else EVERYONE
        return Plan(address.to[:limits.replies], to, address)
    order = _quietest_first(group.members, group.lines)
    if address.named:
        order.sort(key=lambda key: key not in address.named)
    if address.everyone:
        return Plan(tuple(order[:limits.replies]), EVERYONE, address)
    if selected:
        return Plan((selected,), selected, address)
    if not address.named and _answers_last_speaker(text, group.lines):
        return Plan((group.lines[-1].speaker,), EVERYONE, address)
    return Plan((order[0],), EVERYONE, address)


def _resting(lines: tuple[Line, ...], cooldown: int) -> bool:
    """Whether more than one companion answered any of the last `cooldown` messages."""
    answered, messages = 0, 0
    for line in reversed(lines):
        if messages >= cooldown:
            return False
        if line.speaker == USER:
            answered, messages = 0, messages + 1
        elif not line.reaction:
            answered += 1
            if answered > 1:
                return True
    return False


HEAVY = {"sadness", "loneliness", "anxiety"}


def is_serious(assessment: dict) -> bool:
    """Whether a reply's own assessment of the message suggests the user is upset."""
    return (assessment.get("intent") in {"venting", "comfort", "reassurance"}
            or (assessment.get("emotion") in HEAVY and (assessment.get("intensity") or 0) >= .6))


def joins_in(text: str, asked: Plan, replies: list[Reply], group: Group, limits: Limits) -> str | None:
    """A companion with a reason to speak up unasked, if there is one."""
    spoken = {reply.speaker for reply in replies}
    waiting = [key for key in _quietest_first(group.members, group.lines) if key not in spoken]
    # The user brought them up, so they may want a word.
    for key in asked.address.named:
        if key in waiting:
            return key
    if _resting(group.lines, limits.cooldown):
        return None
    # Another companion did.
    by_name = addressed(replies[-1].text, group.members)
    for key in (*by_name.to, *by_name.named):
        if key in waiting:
            return key
    if asked.to == EVERYONE and waiting and not carries_little_language(text):
        return waiting[0]
    return None


# --- What each of them is told --------------------------------------------------------------

DIGEST_LINE_CHARS, DIGEST_CHARS = 70, 1_200


def _recent(lines: tuple[Line, ...], chars: int) -> tuple[tuple[Line, ...], tuple[Line, ...]]:
    """(older, recent), where the recent lines fit in `chars`."""
    used = 0
    for index in range(len(lines) - 1, -1, -1):
        used += len(lines[index].text)
        if used > chars:
            return lines[:index + 1], lines[index + 1:]
    return (), lines


def _shortened(text: str, chars: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= chars else text[:chars - 1].rstrip() + "…"


def _digest(group: Group, older: tuple[Line, ...]) -> str:
    """The start of each earlier line, newest kept first when they don't all fit. No model call."""
    kept, used = [], 0
    for line in reversed(older):
        entry = f"{group.label(line.speaker)}: {_shortened(line.text, DIGEST_LINE_CHARS)}"
        if used + len(entry) > DIGEST_CHARS:
            break
        kept.append(entry)
        used += len(entry)
    return " / ".join(reversed(kept))


def _written(member: Member) -> tuple[str, ...]:
    """The ways a companion's own name is written, without family words such as "mom" or "didi"."""
    hindi = [name for name in NICKNAMES.get(member.key, ()) if not name.isascii()][:1]
    return tuple(dict.fromkeys((member.name, member.name.split()[0], *hindi)))


def brief(group: Group, key: str, text: str, asked: Plan, replies: list[Reply],
          limits: Limits) -> tuple[GroupContext, tuple[dict, ...]]:
    """The shared conversation as one companion sees it. Only its own lines are marked as its own."""
    older, recent = _recent(group.lines, limits.context_chars)

    def shown(line: Line) -> dict:
        own = line.speaker == key
        item = {"role": "user" if line.speaker == USER else "assistant" if own else "companion",
                "speaker": "you" if own else group.label(line.speaker), "text": line.text}
        if line.reaction:
            item["reaction"] = True
        if line.to:
            item["to"] = "you" if line.to == key else group.label(line.to)
        return item

    people = ({"name": group.user_name or THE_USER, "who": THE_USER, "here_as": group.user_note},
              *({"name": member.name, "who": "you" if member.key == key else f"AI companion, {member.role}",
                 "here_as": member.note} for member in group.members))
    # When a companion joins in unasked, it should know the message wasn't for it.
    meant_for = "you" if key == asked.to or key in asked.address.to else group.label(asked.to)
    context = GroupContext(
        activity=group.activity, people=people, name=group.member(key).name,
        others=tuple(_written(member) for member in group.members if member.key != key),
        away=absentees(text, group.members), earlier=_digest(group, older), meant_for=meant_for,
        said_since=tuple({"speaker": group.label(reply.speaker), "text": reply.text} for reply in replies),
        heard=tuple(sorted({group.label(line.speaker) for line in group.lines if line.speaker not in (USER, key)}
                           | {group.label(reply.speaker) for reply in replies})),
    )
    return context, tuple(shown(line) for line in recent)


# --- The exchange ---------------------------------------------------------------------------

Speak = Callable[[str, GroupContext, tuple[dict, ...], bool], Awaitable[Reply | None]]


async def converse(text: str, group: Group, selected: str | None, speak: Speak,
                   limits: Limits) -> tuple[str, list[Reply]]:
    """(who the message was for, the companions' replies in order).

    `speak(key, context, transcript, first)` gets one companion's reply, or None if it has nothing fit
    to say. Each is told everything said so far, including the replies already given to this message.
    Only the first reply has to succeed: later ones are dropped if they fail, run out of budget or take
    too long. Nobody speaks twice, so an exchange always ends.
    """
    asked = plan(text, group, selected, limits)
    queue, unasked, replies = list(asked.speakers), 0, []
    # Someone in distress gets one answer, and so does whatever they say next.
    quiet = looks_like_crisis(text) or any(line.speaker == USER and looks_like_crisis(line.text) for line in group.lines)
    clock = asyncio.get_running_loop().time
    deadline = None
    while queue:
        key = queue.pop(0)
        context, transcript = brief(group, key, text, asked, replies, limits)
        if not replies:
            reply = await speak(key, context, transcript, True)
            deadline = clock() + limits.seconds
        else:
            try:
                reply = await asyncio.wait_for(speak(key, context, transcript, False), max(0, deadline - clock()))
            except Exception as error:
                log_event(logger, "group_reply_skipped", level=logging.WARNING, reason=type(error).__name__)
                break
        if reply is None:
            continue
        if reply.crisis and replies:
            # Safety information replaces whatever banter came before it.
            return asked.to, [reply]
        replies.append(reply)
        if quiet or reply.crisis or reply.ends or len(replies) >= min(limits.replies, len(group.members)):
            break
        if not queue and unasked < limits.follow_ups and (joining := joins_in(text, asked, replies, group, limits)):
            queue.append(joining)
            unasked += 1
    return asked.to, replies

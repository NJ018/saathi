"""Which bank prompt a companion asks next, so the user rarely hears one twice.

History is per account and comes from its own saved Truth or Dare matches, each of which keeps the
IDs of the prompts it showed and when (`state["shown"]`). Nothing else is stored, so it survives
logout, restarts and other devices with no new table. A prompt counts once it has been shown.

Order of preference: never one already shown in this match; then prompts the account has never
seen; once those run out, the least recently shown. Within that, a category not used in the last two
picks, and wording that isn't close to a prompt just shown.
"""
import re
from collections.abc import Iterable
from random import Random

from app.games.truth_or_dare.bank import Prompt

RECYCLE_FROM = 5        # when every prompt has been seen, choose among this many of the oldest
SPREAD = 2              # categories to avoid repeating back to back
SIMILAR = .5            # share of words two prompts may have in common
WORD = re.compile(r"\w+")


def exposure(states: Iterable[dict]) -> dict[str, int]:
    """{prompt id: when it was last shown, in epoch ms} across the given match states."""
    seen: dict[str, int] = {}
    for state in states:
        for entry in state.get("shown", ()) if isinstance(state, dict) else ():
            if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str) and isinstance(entry[1], int):
                seen[entry[0]] = max(entry[1], seen.get(entry[0], entry[1]))
    return seen


def words(text: str) -> frozenset[str]:
    return frozenset(word for word in WORD.findall(text.casefold()) if len(word) > 3)


def close(a: str, b: str) -> bool:
    left, right = words(a), words(b)
    return bool(left and right) and len(left & right) / min(len(left), len(right)) > SIMILAR


def choose(candidates: list[Prompt], seen: dict[str, int], used_here: Iterable[str], recent: list[Prompt],
           rng: Random) -> Prompt | None:
    """The next prompt from `candidates`, or None if every one has been used in this match.

    `seen` is the account's history, `used_here` the IDs this match has shown and `recent` the
    prompts it showed last, oldest first."""
    used = set(used_here)
    pool = [prompt for prompt in candidates if prompt.id not in used]
    if not pool:
        return None
    unseen = [prompt for prompt in pool if prompt.id not in seen]
    if unseen:
        pool = unseen
    else:
        pool = sorted(pool, key=lambda prompt: (seen[prompt.id], prompt.id))[:RECYCLE_FROM]
    categories = {prompt.category for prompt in recent[-SPREAD:]}
    pool = [prompt for prompt in pool if prompt.category not in categories] or pool
    distinct = [prompt for prompt in pool if not any(close(prompt.text, other.text) for other in recent[-5:])]
    return rng.choice(sorted(distinct or pool, key=lambda prompt: prompt.id))

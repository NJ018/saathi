"""Which questions a new Quiz Battle match asks, and in what order. Pure functions.

History comes from the account's own saved quiz matches (app.services.games reads them): a
question counts as seen once a match has shown it, and questions picked by an unfinished match
but not shown yet are held back for that match. Nothing else is stored, so a finished,
abandoned or restarted match frees its unshown questions, and history lasts as long as the
matches do. Deleting a match forgets what it showed.

Picking works like a shuffle bag kept per account:
1. Only questions in the chosen category (every category for Surprise Me) that no unfinished
   match holds, counting near-duplicates as one.
2. Unseen questions first, chosen at random. Seen ones only when too few unseen ones remain:
   fewest showings first, then the longest ago.
3. In Surprise Me, an even share per category, and the share is given up before an unseen
   question would be passed over for a seen one.
4. One question per near-duplicate group, and different films or objects where possible.
Then the order: no category or topic twice in a row where that can be avoided.
"""
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from random import Random

from app.games.quiz.bank import CATEGORIES, Bank, Question

MIXED = "mixed"
UNFINISHED = ("active", "paused")


class NotEnoughQuestions(Exception):
    def __init__(self, available: int):
        self.available = available
        super().__init__(f"only {available} questions are available")


@dataclass(frozen=True)
class Seen:
    count: int
    last: int     # epoch milliseconds when last shown


def history(matches: Iterable[tuple[str, dict]]) -> tuple[dict[str, Seen], set[str]]:
    """(question ID -> Seen, IDs held back) from the account's quiz matches, as (status, state)."""
    shown: dict[str, list[int]] = {}
    held: set[str] = set()
    for status, state in matches:
        for item in state.get("questions", ()):
            if item.get("shown_at") is not None:
                shown.setdefault(item["id"], []).append(item["shown_at"])
            elif status in UNFINISHED:
                held.add(item["id"])
    return {qid: Seen(len(times), max(times)) for qid, times in shown.items()}, held


def available(bank: Bank, category: str, held: set[str]) -> list[Question]:
    """Questions a new match in `category` may use."""
    blocked = {bank.by_id[qid].group for qid in held if qid in bank.by_id}
    return [question for question in bank.questions if (category == MIXED or question.category == category)
            and question.id not in held and question.group not in blocked]


def capacity(bank: Bank, category: str, held: set[str]) -> int:
    """The longest match `category` can have now: one question per near-duplicate group."""
    return len({question.group for question in available(bank, category, held)})


def quotas(categories: list[str], length: int, rng: Random) -> dict[str, int]:
    """An even share for each category; the remainder goes to categories chosen at random."""
    base, extra = divmod(length, len(categories))
    share = dict.fromkeys(categories, base)
    for category in rng.sample(categories, extra):
        share[category] += 1
    return share


def pick(bank: Bank, category: str, length: int, seen: dict[str, Seen], held: set[str],
         rng: Random) -> list[Question]:
    if category != MIXED and category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r}")
    pool = available(bank, category, held)
    if len({question.group for question in pool}) < length:
        raise NotEnoughQuestions(capacity(bank, category, held))
    # A group is as fresh as its most-shown, most recently shown member.
    group_seen: dict[str, Seen] = {}
    for question in bank.questions:
        if mark := seen.get(question.id):
            old = group_seen.get(question.group)
            group_seen[question.group] = mark if old is None else Seen(old.count + mark.count, max(old.last, mark.last))
    draw = {question.id: rng.random() for question in pool}
    mixed = category == MIXED
    share = quotas(sorted({question.category for question in pool}), length, rng) if mixed else {}
    chosen: list[Question] = []
    groups, topics, per_category = set(), set(), Counter()

    def priority(question: Question) -> tuple:
        mark = group_seen.get(question.group)
        return (mark is not None,
                mixed and per_category[question.category] >= share[question.category],
                question.topic is not None and question.topic in topics,
                mark.count if mark else 0, mark.last if mark else 0, draw[question.id])

    while len(chosen) < length:
        best = min((question for question in pool if question.group not in groups), key=priority)
        chosen.append(best)
        groups.add(best.group)
        per_category[best.category] += 1
        if best.topic:
            topics.add(best.topic)
    return arrange(chosen, rng)


def arrange(questions: list[Question], rng: Random) -> list[Question]:
    """A random order that avoids the same category, or the same topic, twice in a row where it can.
    The category with the most questions left goes next, so the end isn't left with a run."""
    left = list(questions)
    rng.shuffle(left)
    order: list[Question] = []
    while left:
        previous = order[-1] if order else None

        def clashes(question: Question) -> tuple[bool, bool]:
            if previous is None:
                return False, False
            return (question.category == previous.category,
                    question.topic is not None and question.topic == previous.topic)

        remaining = Counter(question.category for question in left)
        best = min(left, key=lambda question: (*clashes(question), -remaining[question.category]))
        options = [question for question in left
                   if (*clashes(question), -remaining[question.category])
                   == (*clashes(best), -remaining[best.category])]
        nxt = rng.choice(options)
        order.append(nxt)
        left.remove(nxt)
    return order

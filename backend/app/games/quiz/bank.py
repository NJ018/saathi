"""Quiz Battle's question banks: loading, checking and naming the questions in questions/*.json.

Each file holds one category as a JSON array of {question, category, answer, choices}. Files
are read once per process (default_bank) and never sent to the browser: answers stay here.

A record is playable when it is well formed, its answer is exactly one of two or four
distinct choices, and review.json doesn't exclude it. Problems are collected, not raised, so
one bad record can't stop the game. They are listed in Bank.problems by file and position
(never by text, so logs can't carry content).

Identities. A question's ID is a hash of its category and its normalized text, so it survives
reordering, reformatting and changes to its choices or answer, and is the same in every process.
Exact duplicates (same normalized text, answer and choices) keep one copy; duplicates whose
answers or choices disagree are all dropped, since nobody can say which is right. Near-duplicates
(same answer and most of the same words) share a `group`, and questions about the same film or
object share a `topic`; selection keeps a group to one question per match and spreads topics out.
The bank's `version` changes whenever playable content changes; saved matches keep their own copy
of each question, so a new version never changes a match already started.

Two languages. A record may instead hold its question, answer and every choice in both content
languages, {"en": ..., "hinglish": ...} (app.games.localized), all of them or none. Such a record names
the language it was first written in (`language`, "english" or "hinglish") and carries its `id`, which
must be the ID of that wording: a translation keeps the question's identity, its review exclusion and
its place in match history, and can't invent a new one. The answer must be the same choice, at the same
position, in both languages. A question's fields keep its own-language wording, so play reads what it
read before the translation was added; `in_language` gives the other. A record in one language may
carry `id` and `language` too, and its `id` must then match. Records without a `language` are never
assumed to be in one.
"""
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from app.games import localized

QUESTION_DIR = Path(__file__).parent / "questions"
REVIEW_FILE = Path(__file__).parent / "review.json"

# File stem and category key -> the name players see.
CATEGORIES = {
    "movie": "Movie Trivia",
    "movie-clue": "Guess the Movie",
    "object-guess": "Guess the Object",
    "nostalgia": "Back to Childhood",
    "brain-teasers": "Brain Teasers",
}
# Categories whose answer names the thing the question is about: a film, an object, a game.
TOPICAL = {"movie", "movie-clue", "object-guess", "nostalgia"}
CHOICE_COUNTS = (2, 4)
NEAR_DUPLICATE = 0.5        # share of words two questions with the same answer must have in common

_QUOTES = dict.fromkeys(map(ord, "'\"`‘’“”"), None)
# Choices about the set as a whole ("None of these", "Both") stay last when choices are shuffled.
_WHOLE_SET = re.compile(r"^(?:all|none|both|neither)(?: one)?(?: of (?:these|them|the above|the options))?$")
# Choices that name another choice by position can't be shuffled at all.
_BY_POSITION = re.compile(r"\b(?:both|either|neither) [a-d] (?:and|or|nor) [a-d]\b|\b(?:first|last) (?:two|three)\b"
                          r"|\boptions? [a-d]\b")


def normalize(text: str) -> str:
    """Text for comparing questions: case, quotes, spacing and sentence punctuation ignored.
    Digits, decimal points, minus signs, operators and words such as "not" are kept."""
    text = unicodedata.normalize("NFKC", text).casefold().translate(_QUOTES)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    text = re.sub(r"[!?,;:…()\[\]{}]", " ", text)
    text = re.sub(r"(?<=[^\W\d_])[-–—](?=[^\W\d_])", " ", text)
    return " ".join(text.split())


def question_id(category: str, text: str) -> str:
    return "q" + hashlib.sha256(f"{category}\x1f{normalize(text)}".encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Question:
    id: str
    category: str
    text: str
    answer: str
    choices: tuple[str, ...]
    group: str                  # near-duplicates share one; otherwise the question's own ID
    topic: str | None           # what the question is about, in topical categories
    last: tuple[str, ...] = ()  # choices about the whole set, kept after the others
    language: str | None = None  # the language of text, answer and choices, when the record names it
    # A bilingual record's wordings, (language, text, answer, choices) for each content language, every
    # choice at its position in `choices`. Empty for a record written in one language.
    wordings: tuple[tuple[str, str, str, tuple[str, ...]], ...] = ()

    @property
    def languages(self) -> tuple[str, ...]:
        """The languages this question can be shown in; none known for a record that doesn't say."""
        return tuple(wording[0] for wording in self.wordings) or ((self.language,) if self.language else ())

    def in_language(self, language: str) -> "Question":
        """The question, answer and choices in `language`, a content language, each choice where it was.
        A question written in one language comes back as it is."""
        language = localized.content(language)
        positions = [self.choices.index(choice) for choice in self.last]
        for found, text, answer, choices in self.wordings:
            if found == language:
                return replace(self, language=language, text=text, answer=answer, choices=choices,
                               last=tuple(choices[position] for position in positions))
        return self


@dataclass(frozen=True)
class Problem:
    file: str
    index: int          # position in the file, or -1 for the file itself
    code: str
    question: str = ""  # the ID, where the record had enough to compute one


@dataclass(frozen=True)
class Bank:
    version: str
    questions: tuple[Question, ...]
    problems: tuple[Problem, ...]
    read: int                                   # records found in the files
    by_id: dict[str, Question] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self):
        self.by_id.update((question.id, question) for question in self.questions)

    def count(self, code: str) -> int:
        return sum(problem.code == code for problem in self.problems)


@dataclass(frozen=True)
class _Record:
    file: str
    index: int
    question: Question


def _check(file: str, index: int, record: object, category: str) -> Question | Problem:
    if not isinstance(record, dict):
        return Problem(file, index, "not_an_object")
    text, answer, choices = record.get("question"), record.get("answer"), record.get("choices")
    if record.get("category") not in CATEGORIES:
        return Problem(file, index, "unknown_category")
    if record["category"] != category:
        return Problem(file, index, "category_mismatch")
    if any(map(localized.is_bilingual, (text, answer, *(choices if isinstance(choices, list) else ())))):
        return _check_bilingual(file, index, record, category)
    if not isinstance(text, str) or not text.strip() or not isinstance(answer, str) or not answer.strip():
        return Problem(file, index, "empty_text")
    qid = question_id(category, text)
    if "id" in record and record["id"] != qid:
        return Problem(file, index, "id_mismatch", qid)
    if "language" in record and record["language"] not in localized.LANGUAGES:
        return Problem(file, index, "unknown_language", qid)
    if (not isinstance(choices, list) or len(choices) not in CHOICE_COUNTS
            or not all(isinstance(choice, str) and choice.strip() for choice in choices)):
        return Problem(file, index, "bad_choices", qid)
    choices = tuple(choice.strip() for choice in choices)
    answer = answer.strip()
    if len({normalize(choice) for choice in choices}) != len(choices):
        return Problem(file, index, "duplicate_choices", qid)
    if choices.count(answer) != 1:
        return Problem(file, index, "answer_not_in_choices", qid)
    if any(_BY_POSITION.search(normalize(choice)) for choice in choices):
        return Problem(file, index, "order_sensitive", qid)
    text = text.replace("\r\n", "\n").strip()
    last = tuple(choice for choice in choices if _WHOLE_SET.match(normalize(choice)))
    return Question(qid, category, text, answer, choices, group=qid,
                    topic=normalize(answer) if category in TOPICAL else None, last=last,
                    language=record.get("language"))


def _check_bilingual(file: str, index: int, record: dict, category: str) -> Question | Problem:
    """A record written in both languages. Each language is checked as a record of its own would be, and
    the answer must be the same choice in both."""
    text, answer, choices, language = (record.get(key) for key in ("question", "answer", "choices", "language"))
    if language not in localized.LANGUAGES:
        return Problem(file, index, "unknown_language")
    if not isinstance(choices, list) or len(choices) not in CHOICE_COUNTS:
        return Problem(file, index, "bad_choices")
    values = [text, answer, *choices]
    if any(map(localized.problem, values)):
        return Problem(file, index, "bad_translation")
    if localized.mixed(values):
        return Problem(file, index, "partly_translated")
    qid = question_id(category, text[localized.key(language)])
    if record.get("id") != qid:
        return Problem(file, index, "id_mismatch" if "id" in record else "missing_id", qid)
    wordings = {}
    for found in localized.LANGUAGES:
        key = localized.key(found)
        own = tuple(choice[key].strip() for choice in choices)
        if len({normalize(choice) for choice in own}) != len(own):
            return Problem(file, index, "duplicate_choices", qid)
        if own.count(answer[key].strip()) != 1:
            return Problem(file, index, "answer_not_in_choices", qid)
        if any(_BY_POSITION.search(normalize(choice)) for choice in own):
            return Problem(file, index, "order_sensitive", qid)
        wordings[found] = (text[key].replace("\r\n", "\n").strip(), answer[key].strip(), own)
    if len({own.index(right) for _, right, own in wordings.values()}) != 1:
        return Problem(file, index, "answer_mismatch", qid)
    # A choice about the whole set stays last in every language when the regex knows it in any.
    whole = [position for position in range(len(choices))
             if any(_WHOLE_SET.match(normalize(own[position])) for *_, own in wordings.values())]
    text, answer, own = wordings[language]
    return Question(qid, category, text, answer, own, group=qid,
                    topic=normalize(answer) if category in TOPICAL else None,
                    last=tuple(own[position] for position in whole), language=language,
                    wordings=tuple((found, *wording) for found, wording in wordings.items()))


def _identity(question: Question) -> tuple:
    return normalize(question.answer), tuple(sorted(normalize(choice) for choice in question.choices))


def _translation(question: Question) -> tuple:
    """What a bilingual question says in each language, each choice paired with its translation."""
    said = tuple((found, normalize(text), normalize(answer)) for found, text, answer, _ in question.wordings)
    return said, tuple(sorted(zip(*(tuple(map(normalize, choices)) for *_, choices in question.wordings))))


def _words(question: Question) -> set[str]:
    return set(normalize(question.text).split())


def _groups(questions: list[Question]) -> dict[str, str]:
    """Near-duplicates: questions with the same answer and at least NEAR_DUPLICATE of their words in
    common. Returns ID -> group, where a group is named after its smallest ID."""
    parent = {question.id: question.id for question in questions}

    def root(qid: str) -> str:
        while parent[qid] != qid:
            parent[qid] = parent[parent[qid]]
            qid = parent[qid]
        return qid

    by_answer: dict[str, list[tuple[str, set[str]]]] = {}
    for question in questions:
        by_answer.setdefault(normalize(question.answer), []).append((question.id, _words(question)))
    for items in by_answer.values():
        for position, (first, words) in enumerate(items):
            for second, others in items[position + 1:]:
                if len(words & others) / max(1, len(words | others)) >= NEAR_DUPLICATE:
                    low, high = sorted((root(first), root(second)))
                    parent[high] = low
    return {qid: root(qid) for qid in parent}


def _review(path: Path) -> dict[str, str]:
    """Question IDs excluded after review, with the reason."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {item["id"]: item["reason"] for item in data.get("exclude", [])}


def load(directory: Path = QUESTION_DIR, review: Path = REVIEW_FILE) -> Bank:
    problems: list[Problem] = []
    records: list[_Record] = []
    read = 0
    for category in CATEGORIES:
        path = directory / f"{category}.json"
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems.append(Problem(path.name, -1, "unreadable_file"))
            continue
        if not isinstance(rows, list):
            problems.append(Problem(path.name, -1, "not_a_list"))
            continue
        read += len(rows)
        for index, row in enumerate(rows):
            checked = _check(path.name, index, row, category)
            if isinstance(checked, Problem):
                problems.append(checked)
            else:
                records.append(_Record(path.name, index, checked))

    # Exact duplicates: the same text in any category. Keep one copy only if every copy agrees, and
    # copies in both languages on their translation too; a translated copy is kept over one that isn't.
    by_text: dict[str, list[_Record]] = {}
    for record in records:
        by_text.setdefault(normalize(record.question.text), []).append(record)
    kept: list[Question] = []
    for copies in by_text.values():
        copies.sort(key=lambda item: (item.question.id, not item.question.wordings, item.question.text,
                                      item.question.choices))
        if (len({_identity(item.question) for item in copies}) > 1
                or len({_translation(item.question) for item in copies if item.question.wordings}) > 1):
            problems += [Problem(item.file, item.index, "conflicting_duplicate", item.question.id) for item in copies]
            continue
        kept.append(copies[0].question)
        problems += [Problem(item.file, item.index, "duplicate", item.question.id) for item in copies[1:]]

    excluded = _review(review)
    where = {record.question.id: record for record in records}
    for qid in sorted(excluded.keys() & {question.id for question in kept}):
        problems.append(Problem(where[qid].file, where[qid].index, "excluded_in_review", qid))
    kept = sorted((question for question in kept if question.id not in excluded), key=lambda item: item.id)
    groups = _groups(kept)
    questions = tuple(Question(**{**question.__dict__, "group": groups[question.id]}) for question in kept)
    digest = hashlib.sha256()
    for question in questions:
        content = [question.id, question.category, question.text, question.answer, question.choices]
        digest.update(json.dumps(content + ([question.wordings] if question.wordings else []),
                                 ensure_ascii=False).encode())
    problems.sort(key=lambda item: (item.file, item.index, item.code))
    return Bank("b" + digest.hexdigest()[:12], questions, tuple(problems), read)


@lru_cache(maxsize=1)
def default_bank() -> Bank:
    """The bank this process plays with, read on first use."""
    return load()

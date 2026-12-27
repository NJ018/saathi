"""Relax Together bedtime stories: the curated library, stories written on request, and narration.

Writing a story (docs/RELAX_TOGETHER.md#written-stories):

1. A repeated `request_id` returns what the first request produced and calls nothing.
2. Fixed choices are checked: theme, length, language and an eligible companion. Writing must be switched
   on and the account must have room for another saved story.
3. Budget is reserved, with the token budget checked first: one attempt from the daily attempt allowance,
   one story from the daily story allowance and one chat turn.
4. A `pending` record is committed, so a second request with the same ID can't start another generation.
5. With no transaction open, the writer is asked once, and once more if its answer fails the local checks
   (shape, length, script). The reviewer then reads the whole story against its own policy. That is two
   requests on the normal path and never more than three (each may be retried by the SDK,
   `provider_max_retries` times).
6. Only an accepted story gets its text saved, for `relax_story_days`. A rejected, malformed or unreviewed
   story keeps no text and nothing is shown; the reply names a curated story to read instead. A story
   whose record disappeared while it was being written (pruned, or its account deleted) is dropped.
7. Usage, kept apart from results:
   - the tokens the models report are always recorded;
   - once any request has been sent, the attempt and the chat turn stay used, whatever happened next,
     because a request that timed out or failed may still be billed. Only a generation that sent
     nothing gives them back;
   - the story allowance counts stories delivered: it is given back when nothing is shown.
   So failures can't buy unlimited requests: `relax_story_daily_attempts` (10) bounds them per account.

Narration reads a curated or accepted story by its ID, so no request can have arbitrary text spoken.
Every request checks the story belongs to the account and is still live, and that the companion may be
used, before anything is looked up. The TTS budget is reserved first and shared with the rest of JoySide AI.
Audio is kept in this process's memory for an hour (at most 24 readings and 48 MB) so a replay doesn't
pay again; it is never written to disk or the database, and a restart or another worker starts empty.
The same reading asked for twice at once is synthesized once. Audio for a story deleted or expired while
it was being made is thrown away, though its characters stay counted: they were sent.
"""
import asyncio
import base64
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app import llm
from app.db import fence
from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import log_event
from app.db.models import RelaxStory, User, utcnow
from app.graph.nodes.respond import reported_usage
from app.relax import content, stories
from app.relax.catalog import STORY_THEMES
from app.repositories import relax as repository
from app.repositories import usage as usage_repository
from app.schemas.relax import (GeneratedStoryOut, NarrationIn, NarrationOut, StoryCreate, StoryLibrary, StoryOut,
                               StorySummary)
from app.services import eligibility, provider_gate, usage
from app.services.relax import as_utc, unavailable_language
from app.voice.delivery import spoken_text
from app.voice.tts import synthesize

logger = logging.getLogger(__name__)

RELAX_STORIES = usage.Meter("saathi", "relax_stories", "relax_story_daily_limit", "relax_story_global_daily_limit",
                            "story")
RELAX_STORY_DAILY_ATTEMPTS = usage.Meter("saathi", "relax_story_attempts", "relax_story_daily_attempts",
                                   "relax_story_global_daily_attempts", "story-writing")
PENDING_FOR = timedelta(minutes=10)         # a generation still pending after this was cut off
REJECTED_FOR = timedelta(days=1)            # long enough to answer a repeated request, with no text kept
NOT_SHOWN = {
    "rejected": "This story didn't pass JoySide AI's gentle-content check, so it isn't shown. "
                "Try another theme, or read one of the curated stories.",
    "malformed": "This story didn't come out right, so it isn't shown. "
                 "You can try again, or read one of the curated stories.",
    "unavailable": "New stories can't be written just now. The curated stories are ready to read.",
}


# Curated stories to offer when a written one isn't shown, nearest to the theme first.
ALTERNATIVES = {
    "forest": ("owl-night-watch", "lantern-fireflies"), "sea": ("paper-boat", "houseboat-lake"),
    "moon": ("moon-baker", "slow-tortoise-moon"), "rain": ("tea-stall-rain", "rainy-library"),
    "garden": ("nani-garden",), "mountain": ("first-snow", "cloud-shepherd"), "train": ("night-train-hills",),
    "animal-friend": ("red-panda-sleep", "little-elephant-river"),
}


def alternative(theme: str, language: str) -> StorySummary | None:
    """A curated story in the language asked for, close to the theme when one is."""
    library = content.stories()
    for story_id in (*ALTERNATIVES.get(theme, ()), *sorted(library)):
        if (story := library.get(story_id)) and language in story.languages:
            return curated_summary(story, language)
    return None


def not_shown(reason: str, theme: str, language: str, replayed: bool = False) -> GeneratedStoryOut:
    return GeneratedStoryOut(status="rejected", detail=NOT_SHOWN[reason], replayed=replayed,
                             alternative=alternative(theme, language))


def story_unavailable() -> NotFoundError:
    return NotFoundError("This story is no longer available. Choose a curated story or write a new one.",
                         code="story_unavailable")


# --- Reading -------------------------------------------------------------------------------------

def curated_summary(story: content.Story, language: str) -> StorySummary:
    return StorySummary(id=story.id, title=story.title[language], language=language, languages=list(story.languages),
                        category=story.category, ages=story.ages, minutes=story.minutes(language),
                        words=story.words(language))


def generated_summary(row: RelaxStory) -> StorySummary:
    total = sum(content.words(item) for item in row.paragraphs or [])
    return StorySummary(id=row.id, title=row.title or "", language=row.language, languages=[row.language],
                        category="generated", ages=row.ages, minutes=max(1, -(-total // content.READING_PACE)),
                        words=total, generated=True, theme=row.theme, created_at=as_utc(row.created_at),
                        expires_at=as_utc(row.expires_at))


def generated_out(row: RelaxStory) -> StoryOut:
    return StoryOut(**generated_summary(row).model_dump(), paragraphs=list(row.paragraphs or []))


def live(row: RelaxStory | None, now: datetime) -> bool:
    return row is not None and row.status == "accepted" and as_utc(row.expires_at) > now


async def library(db: AsyncSession, user_id: str) -> StoryLibrary:
    """The account's saved generated stories and what it may still write today. Curated titles are in
    the catalogue."""
    now = utcnow()
    rows = await repository.live_stories(db, user_id, now)
    used = (await usage_repository.quantities(db, user_id, usage.usage_day())).get(
        (RELAX_STORIES.provider, RELAX_STORIES.metric), 0)
    return StoryLibrary(stories=[generated_summary(row) for row in rows], daily_limit=settings.relax_story_daily_limit,
                        written_today=used, saved_limit=settings.relax_story_saved_limit,
                        keep_days=settings.relax_story_days, narration=narration_ready())


async def read(db: AsyncSession, user_id: str, story_id: str, language: str) -> StoryOut:
    if curated := content.stories().get(story_id):
        if language not in curated.languages:
            raise unavailable_language(curated.languages)
        return StoryOut(**curated_summary(curated, language).model_dump(), paragraphs=list(curated.paragraphs[language]))
    row = await repository.story(db, user_id, story_id)
    if not live(row, utcnow()):
        raise story_unavailable()
    return generated_out(row)


async def delete(db: AsyncSession, user_id: str, story_id: str) -> None:
    if not await repository.delete_story(db, user_id, story_id):
        raise story_unavailable()
    await db.commit()
    forget_audio(user_id, story_id)
    log_event(logger, "relax_story_deleted")


# --- Writing -------------------------------------------------------------------------------------

@dataclass
class Outcome:
    draft: stories.Draft | None
    result: str                 # accepted, rejected, malformed or unavailable
    tokens: int = 0
    requests: int = 0


async def write_and_review(body: StoryCreate, character) -> Outcome:
    """Ask the writer (once more if the answer fails the local checks), then the reviewer. Touches no
    database, so no transaction is open while the models answer. When every provider place stays taken
    (app.services.provider_gate) nothing is sent, and the story is unavailable with its budget given back."""
    fence.assert_no_open_transaction("relax story")
    try:
        async with provider_gate.provider_slot("story"):
            return await _write_and_review(body, character)
    except provider_gate.ProviderBusyError:
        log_event(logger, "relax_story_unavailable", level=logging.WARNING, stage="queue", reason="busy")
        return Outcome(None, "unavailable")


async def _write_and_review(body: StoryCreate, character) -> Outcome:
    counter = [0]
    token = llm.provider_requests.set(counter)
    tokens = 0
    try:
        system, request = stories.writer_request(body.theme, body.length, body.language, character)
        draft = None
        for attempt in range(1, settings.relax_story_attempts + 1):
            try:
                answer = await llm.story_model().ainvoke([SystemMessage(system), HumanMessage(request)])
            except Exception as error:
                llm.spend_blocked(error)
                log_event(logger, "relax_story_unavailable", level=logging.WARNING, stage="write",
                          reason=type(error).__name__)
                return Outcome(None, "unavailable", tokens, counter[0])
            tokens += reported_usage(answer)[2]
            try:
                draft = stories.check(stories.parse(answer.content), body.language, body.length)
                break
            except stories.DraftError as problem:
                log_event(logger, "relax_story_redraft", problem=str(problem), attempt=attempt)
        if draft is None:
            return Outcome(None, "malformed", tokens, counter[0])
        policy, story = stories.review_request(body.theme, body.language, draft)
        try:
            verdict = await llm.story_guard_model().ainvoke([SystemMessage(policy), HumanMessage(story)])
        except Exception as error:
            llm.spend_blocked(error)
            log_event(logger, "relax_story_unavailable", level=logging.WARNING, stage="review",
                      reason=type(error).__name__)
            return Outcome(None, "unavailable", tokens, counter[0])
        tokens += reported_usage(verdict)[2]
        if not stories.accepted(verdict.content):
            return Outcome(None, "rejected", tokens, counter[0])
        return Outcome(draft, "accepted", tokens, counter[0])
    finally:
        llm.provider_requests.reset(token)


def replayed(row: RelaxStory, now: datetime) -> GeneratedStoryOut:
    """What a repeated request gets: the first request's result, with no model asked."""
    if row.status == "pending":
        if now - as_utc(row.created_at) < PENDING_FOR:
            raise ConflictError("This story is still being written.", code="story_in_progress")
        return not_shown("unavailable", row.theme, row.language, replayed=True)
    if row.status == "rejected":
        return not_shown("rejected", row.theme, row.language, replayed=True)
    if not live(row, now):
        raise story_unavailable()
    return GeneratedStoryOut(status="accepted", story=generated_out(row), replayed=True)


async def generate(db: AsyncSession, user_id: str, body: StoryCreate) -> GeneratedStoryOut:
    now = utcnow()
    if existing := await repository.story_by_request(db, user_id, body.request_id):
        return replayed(existing, now)
    if not settings.relax_story_daily_limit:
        raise AppError("Writing new stories is switched off. The curated stories are ready to read.",
                       code="stories_off", status_code=403)
    if body.theme not in STORY_THEMES:
        raise AppError("Choose one of the story themes.", code="invalid_theme", status_code=422)
    profile = await db.get(User, user_id)
    character = None
    if body.companion:
        character = eligibility.find_character(body.companion)
        eligibility.ensure_eligible(character, profile)
    if len(await repository.live_stories(db, user_id, now)) >= settings.relax_story_saved_limit:
        raise ConflictError(f"You can keep {settings.relax_story_saved_limit} written stories at a time. "
                            "Delete one to write another.", code="story_limit")
    await usage.ensure_available(db, user_id, usage.CHAT_TOKENS)
    reserved = []
    try:
        for meter in (RELAX_STORY_DAILY_ATTEMPTS, RELAX_STORIES, usage.CHAT_TURNS):
            reserved.append(await usage.reserve(db, user_id, meter))
    except Exception:
        for reservation in reserved:
            await usage.release(db, reservation)
        raise
    attempt, slot, turn = reserved
    row = RelaxStory(id=str(uuid4()), user_id=user_id, status="pending", language=body.language, theme=body.theme,
                     ages="all", request_id=body.request_id, created_at=now, expires_at=now + PENDING_FOR)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        # The same request is being handled elsewhere: answer as a repeat. Nothing was sent, so the budget goes back.
        await db.rollback()
        for reservation in reserved:
            await usage.release(db, reservation)
        if existing := await repository.story_by_request(db, user_id, body.request_id):
            return replayed(existing, utcnow())
        raise
    started = time.perf_counter()
    outcome = await write_and_review(body, character)
    if outcome.tokens:
        await usage.record(db, user_id, usage.CHAT_TOKENS, outcome.tokens)
    if outcome.requests == 0:
        await usage.release(db, attempt)
        await usage.release(db, turn)
    finished = utcnow()
    if outcome.draft is None:
        row.status, row.expires_at = "rejected", finished + REJECTED_FOR
    else:
        row.status, row.title, row.paragraphs = "accepted", outcome.draft.title, list(outcome.draft.paragraphs)
        row.expires_at = finished + timedelta(days=settings.relax_story_days)
    try:
        await db.commit()
    except StaleDataError:
        # The pending record was deleted while the models answered: nothing may be kept or shown.
        await db.rollback()
        outcome = Outcome(None, "unavailable", outcome.tokens, outcome.requests)
    if outcome.draft is None:
        await usage.release(db, slot)
    log_event(logger, "relax_story_written", result=outcome.result, language=body.language, length=body.length,
              companion=bool(character), requests=outcome.requests, tokens=outcome.tokens,
              ms=round((time.perf_counter() - started) * 1000))
    if outcome.draft is None:
        return not_shown(outcome.result, body.theme, body.language)
    return GeneratedStoryOut(status="accepted", story=generated_out(row))


# --- Narration -----------------------------------------------------------------------------------

AUDIO_KEEP_SECONDS = 3600
AUDIO_ENTRIES = 24
AUDIO_BYTES = 48 * 1024 * 1024          # base64 text held at most
AudioKey = tuple[str, str, str, str]    # account, story, language, voice
_audio: OrderedDict[AudioKey, tuple[float, str, int]] = OrderedDict()
_making: dict[AudioKey, asyncio.Future] = {}


def remembered_audio(key: AudioKey) -> tuple[str, int] | None:
    entry = _audio.get(key)
    if entry is None or time.monotonic() - entry[0] > AUDIO_KEEP_SECONDS:
        _audio.pop(key, None)
        return None
    _audio.move_to_end(key)
    return entry[1], entry[2]


def remember_audio(key: AudioKey, audio: str, characters: int) -> None:
    now = time.monotonic()
    for old in [old for old, entry in _audio.items() if now - entry[0] > AUDIO_KEEP_SECONDS]:
        _audio.pop(old)
    _audio[key] = (now, audio, characters)
    _audio.move_to_end(key)
    while _audio and (len(_audio) > AUDIO_ENTRIES or sum(len(entry[1]) for entry in _audio.values()) > AUDIO_BYTES):
        _audio.popitem(last=False)


def forget_audio(user_id: str, story_id: str | None = None) -> None:
    for key in [key for key in _audio if key[0] == user_id and (story_id is None or key[1] == story_id)]:
        _audio.pop(key, None)


async def narration_text(db: AsyncSession, user_id: str, story_id: str, language: str) -> tuple[str, str]:
    """(text to speak, its language) for a story this account may hear now."""
    if curated := content.stories().get(story_id):
        if language not in curated.languages:
            raise unavailable_language(curated.languages)
        return "\n\n".join((curated.title[language], *curated.paragraphs[language])), language
    row = await repository.story(db, user_id, story_id)
    if not live(row, utcnow()):
        raise story_unavailable()
    return "\n\n".join((row.title or "", *(row.paragraphs or []))), row.language


def narration_ready() -> bool:
    return bool(settings.tts_enabled and settings.elevenlabs_api_key and settings.default_voice_id)


def voice_for(companion: str | None, profile: User | None) -> tuple[str, str]:
    """(voice label, ElevenLabs voice ID or "" for the default voice). A companion without a voice of its
    own is read by the default narrator."""
    if companion:
        character = eligibility.find_character(companion)
        eligibility.ensure_eligible(character, profile)
        if character.voice_enabled and character.voice_id:
            return "companion", character.voice_id
    return "narrator", ""


async def narrate(db: AsyncSession, user_id: str, body: NarrationIn) -> NarrationOut:
    profile = await db.get(User, user_id)
    text, language = await narration_text(db, user_id, body.story, body.language)
    label, voice_id = voice_for(body.companion, profile)
    characters = len(spoken_text(text))
    if characters > settings.relax_narration_chars:
        raise AppError("This story is too long to be read aloud in one go.", code="too_long", status_code=422)
    if not settings.tts_enabled or not settings.elevenlabs_api_key or not (voice_id or settings.default_voice_id):
        raise AppError("Reading aloud isn't set up on this server. The story is still here to read.",
                       code="narration_unavailable", status_code=503)
    key = (user_id, body.story, language, voice_id or "default")
    if remembered := remembered_audio(key):
        return NarrationOut(audio_b64=remembered[0], characters=remembered[1], voice=label, replayed=True)
    if (making := _making.get(key)) is not None:
        # Another tab or a double click asked for the same reading a moment ago: wait for it, then check again.
        encoded, characters = await asyncio.shield(making)
        await narration_text(db, user_id, body.story, body.language)
        return NarrationOut(audio_b64=encoded, characters=characters, voice=label, replayed=True)
    making = _making[key] = asyncio.get_running_loop().create_future()
    try:
        encoded = await synthesize_story(db, user_id, body, text, voice_id, characters)
        making.set_result((encoded, characters))
    except BaseException as error:
        making.set_exception(error)
        making.exception()          # waiters, if any, get the same error; none is reported as unread
        raise
    finally:
        _making.pop(key, None)
    remember_audio(key, encoded, characters)
    log_event(logger, "relax_narrated", voice=label, characters=characters, generated=body.story not in content.stories())
    return NarrationOut(audio_b64=encoded, characters=characters, voice=label)


async def synthesize_story(db: AsyncSession, user_id: str, body: NarrationIn, text: str, voice_id: str,
                           characters: int) -> str:
    """Reserve, synthesize and check the story may still be heard. The audio as base64."""
    reservation = await usage.reserve(db, user_id, usage.TTS_CHARACTERS, characters)
    try:
        fence.assert_no_open_transaction("relax narration")
        audio = await synthesize(text, voice_id)
    except Exception as error:
        await usage.release(db, reservation)
        log_event(logger, "relax_narration_failed", level=logging.WARNING, reason=type(error).__name__,
                  status=getattr(error, "status_code", None))
        raise AppError("Reading aloud isn't available right now. The story is still here to read.",
                       code="narration_failed", status_code=502) from None
    if not audio:
        await usage.release(db, reservation)
        raise AppError("Reading aloud isn't available right now. The story is still here to read.",
                       code="narration_failed", status_code=502)
    # Deleted or expired while it was being read: the audio is dropped, never kept or returned.
    await narration_text(db, user_id, body.story, body.language)
    return base64.b64encode(audio).decode("ascii")

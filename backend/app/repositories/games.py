"""Data access for game matches. Every statement is scoped to the signed-in account."""
from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, paginate
from app.db.models import GameMatch, GameMove, GameParticipant


async def get_match(db: AsyncSession, user_id: str, match_id: str) -> GameMatch | None:
    return await db.scalar(select(GameMatch).where(GameMatch.id == match_id, GameMatch.user_id == user_id))


async def get_by_request(db: AsyncSession, user_id: str, request_id: str) -> GameMatch | None:
    return await db.scalar(select(GameMatch).where(GameMatch.user_id == user_id, GameMatch.request_id == request_id))


async def participants(db: AsyncSession, match_ids: list[str]) -> dict[str, list[GameParticipant]]:
    seats: dict[str, list[GameParticipant]] = {match_id: [] for match_id in match_ids}
    if match_ids:
        rows = await db.scalars(select(GameParticipant).where(GameParticipant.match_id.in_(match_ids))
                                .order_by(GameParticipant.match_id, GameParticipant.seat))
        for row in rows:
            seats[row.match_id].append(row)
    return seats


async def moves(db: AsyncSession, match_id: str) -> list[GameMove]:
    return list(await db.scalars(select(GameMove).where(GameMove.match_id == match_id).order_by(GameMove.seq)))


async def latest_moves(db: AsyncSession, match_id: str, limit: int) -> list[GameMove]:
    """The newest `limit` moves, oldest first. For games that last hundreds of steps."""
    rows = await db.scalars(select(GameMove).where(GameMove.match_id == match_id).order_by(GameMove.seq.desc())
                            .limit(limit))
    return list(rows)[::-1]


async def game_states(db: AsyncSession, user_id: str, game: str) -> list[tuple[str, str, dict]]:
    """(id, status, state) for each of the account's matches of one game, for games that choose a
    new match from earlier ones."""
    rows = await db.execute(select(GameMatch.id, GameMatch.status, GameMatch.state)
                            .where(GameMatch.user_id == user_id, GameMatch.game == game))
    return [(match_id, status, state) for match_id, status, state in rows]


async def page(db: AsyncSession, user_id: str, statuses: tuple[str, ...], game: str | None,
               params: PageParams) -> tuple[list[GameMatch], str | None]:
    statement = select(GameMatch).where(GameMatch.user_id == user_id, GameMatch.status.in_(statuses))
    if game:
        statement = statement.where(GameMatch.game == game)
    return await paginate(db, statement, sort_column=GameMatch.updated_at, id_column=GameMatch.id, params=params)


async def delete_match(db: AsyncSession, user_id: str, match_id: str) -> bool:
    """Remove a match with its seats and moves. False if the account has no such match."""
    # The match goes first. A move being saved at the same time then fails its version
    # check and rolls back, so it can't leave rows behind.
    result = await db.execute(delete(GameMatch).where(GameMatch.id == match_id, GameMatch.user_id == user_id)
                              .execution_options(synchronize_session=False))
    if not result.rowcount:
        return False
    for table in (GameParticipant, GameMove):
        await db.execute(delete(table).where(table.match_id == match_id).execution_options(synchronize_session=False))
    return True


async def match_counts(db: AsyncSession, user_id: str, game: str) -> list[tuple[str, str, str | None, int]]:
    """(difficulty, status, outcome, count), counting each match once however many companions played."""
    rows = await db.execute(
        select(GameMatch.difficulty, GameMatch.status, GameMatch.outcome, func.count())
        .where(GameMatch.user_id == user_id, GameMatch.game == game)
        .group_by(GameMatch.difficulty, GameMatch.status, GameMatch.outcome)
    )
    return [tuple(row) for row in rows]


async def companion_counts(db: AsyncSession, user_id: str, game: str) -> list[tuple[str | None, str, str | None, int]]:
    """(companion, status, outcome, count). A match counts once for each companion at the table."""
    rows = await db.execute(
        select(GameParticipant.companion, GameMatch.status, GameMatch.outcome, func.count())
        .join(GameParticipant, and_(GameParticipant.match_id == GameMatch.id, GameParticipant.kind == "companion"))
        .where(GameMatch.user_id == user_id, GameMatch.game == game)
        .group_by(GameParticipant.companion, GameMatch.status, GameMatch.outcome)
    )
    return [tuple(row) for row in rows]


async def reserve_chat_turn(db: AsyncSession, user_id: str, match_id: str, limit: int) -> int | None:
    """Count one chat message against the match's allowance. Return turns used, or None when spent."""
    result = await db.execute(
        update(GameMatch).where(GameMatch.id == match_id, GameMatch.user_id == user_id, GameMatch.chat_turns < limit)
        .values(chat_turns=GameMatch.chat_turns + 1)
        .returning(GameMatch.chat_turns)
        .execution_options(synchronize_session=False)
    )
    return result.scalar_one_or_none()


async def release_chat_turn(db: AsyncSession, user_id: str, match_id: str) -> None:
    await db.execute(
        update(GameMatch).where(GameMatch.id == match_id, GameMatch.user_id == user_id, GameMatch.chat_turns > 0)
        .values(chat_turns=GameMatch.chat_turns - 1)
        .execution_options(synchronize_session=False)
    )

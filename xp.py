from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Literal, Optional

from .database import get_pool

XpType = Literal["text", "voice"]


@dataclass
class GuildUser:
    guild_id: str
    user_id: str
    username: str
    avatar_url: str
    text_xp: int
    voice_xp: int
    last_text_award_at: Optional[datetime]
    voice_join_at: Optional[datetime]
    updated_at: datetime


@dataclass
class LeaderboardEntry:
    user_id: str
    username: str
    xp: int


def _row_to_user(row) -> GuildUser:
    return GuildUser(
        guild_id=row["guild_id"],
        user_id=row["user_id"],
        username=row["username"],
        avatar_url=row["avatar_url"],
        text_xp=int(row["text_xp"]),
        voice_xp=int(row["voice_xp"]),
        last_text_award_at=row["last_text_award_at"],
        voice_join_at=row["voice_join_at"],
        updated_at=row["updated_at"],
    )


async def get_or_create_user(
    guild_id: str, user_id: str, username: str, avatar_url: str
) -> GuildUser:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM guild_users WHERE guild_id = $1 AND user_id = $2",
            guild_id,
            user_id,
        )
        if row is not None:
            if row["username"] != username or row["avatar_url"] != avatar_url:
                await conn.execute(
                    """
                    UPDATE guild_users
                       SET username = $3, avatar_url = $4, updated_at = NOW()
                     WHERE guild_id = $1 AND user_id = $2
                    """,
                    guild_id,
                    user_id,
                    username,
                    avatar_url,
                )
                row = await conn.fetchrow(
                    "SELECT * FROM guild_users WHERE guild_id = $1 AND user_id = $2",
                    guild_id,
                    user_id,
                )
            return _row_to_user(row)

        row = await conn.fetchrow(
            """
            INSERT INTO guild_users (guild_id, user_id, username, avatar_url)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (guild_id, user_id) DO UPDATE SET
              username = EXCLUDED.username,
              avatar_url = EXCLUDED.avatar_url,
              updated_at = NOW()
            RETURNING *
            """,
            guild_id,
            user_id,
            username,
            avatar_url,
        )
        return _row_to_user(row)


async def award_xp(
    guild_id: str,
    user_id: str,
    username: str,
    avatar_url: str,
    type_: XpType,
    amount: int,
) -> None:
    if amount <= 0:
        return
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            if type_ == "text":
                await conn.execute(
                    """
                    INSERT INTO guild_users
                      (guild_id, user_id, username, avatar_url, text_xp, voice_xp, last_text_award_at)
                    VALUES ($1, $2, $3, $4, $5, 0, NOW())
                    ON CONFLICT (guild_id, user_id) DO UPDATE SET
                      username = EXCLUDED.username,
                      avatar_url = EXCLUDED.avatar_url,
                      text_xp = guild_users.text_xp + EXCLUDED.text_xp,
                      last_text_award_at = NOW(),
                      updated_at = NOW()
                    """,
                    guild_id,
                    user_id,
                    username,
                    avatar_url,
                    amount,
                )
            else:
                await conn.execute(
                    """
                    INSERT INTO guild_users
                      (guild_id, user_id, username, avatar_url, text_xp, voice_xp)
                    VALUES ($1, $2, $3, $4, 0, $5)
                    ON CONFLICT (guild_id, user_id) DO UPDATE SET
                      username = EXCLUDED.username,
                      avatar_url = EXCLUDED.avatar_url,
                      voice_xp = guild_users.voice_xp + EXCLUDED.voice_xp,
                      updated_at = NOW()
                    """,
                    guild_id,
                    user_id,
                    username,
                    avatar_url,
                    amount,
                )

            await conn.execute(
                """
                INSERT INTO xp_events (guild_id, user_id, type, amount)
                VALUES ($1, $2, $3, $4)
                """,
                guild_id,
                user_id,
                type_,
                amount,
            )


async def get_user(guild_id: str, user_id: str) -> Optional[GuildUser]:
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM guild_users WHERE guild_id = $1 AND user_id = $2",
            guild_id,
            user_id,
        )
        return _row_to_user(row) if row else None


async def get_rank(guild_id: str, user_id: str, type_: XpType) -> int:
    column = "text_xp" if type_ == "text" else "voice_xp"
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"SELECT {column} AS xp FROM guild_users WHERE guild_id = $1 AND user_id = $2",
            guild_id,
            user_id,
        )
        xp = int(row["xp"]) if row else 0
        higher = await conn.fetchval(
            f"SELECT COUNT(*)::int FROM guild_users WHERE guild_id = $1 AND {column} > $2",
            guild_id,
            xp,
        )
        return int(higher or 0) + 1


async def get_top_all_time(
    guild_id: str, type_: XpType, limit: int = 5
) -> List[LeaderboardEntry]:
    column = "text_xp" if type_ == "text" else "voice_xp"
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT user_id, username, {column} AS xp
              FROM guild_users
             WHERE guild_id = $1
             ORDER BY {column} DESC
             LIMIT $2
            """,
            guild_id,
            limit,
        )
    return [
        LeaderboardEntry(
            user_id=r["user_id"],
            username=r["username"] or r["user_id"],
            xp=int(r["xp"]),
        )
        for r in rows
    ]


async def get_top_since(
    guild_id: str, type_: XpType, since: datetime, limit: int = 5
) -> List[LeaderboardEntry]:
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT user_id, COALESCE(SUM(amount), 0)::int AS total
              FROM xp_events
             WHERE guild_id = $1 AND type = $2 AND created_at >= $3
             GROUP BY user_id
             ORDER BY SUM(amount) DESC
             LIMIT $4
            """,
            guild_id,
            type_,
            since,
            limit,
        )
        if not rows:
            return []
        user_ids = [r["user_id"] for r in rows]
        users = await conn.fetch(
            """
            SELECT user_id, username
              FROM guild_users
             WHERE guild_id = $1 AND user_id = ANY($2::varchar[])
            """,
            guild_id,
            user_ids,
        )
        name_map = {u["user_id"]: u["username"] for u in users}
    return [
        LeaderboardEntry(
            user_id=r["user_id"],
            username=name_map.get(r["user_id"]) or r["user_id"],
            xp=int(r["total"]),
        )
        for r in rows
    ]


async def get_rank_since(
    guild_id: str, user_id: str, type_: XpType, since: datetime
) -> dict:
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT user_id, COALESCE(SUM(amount), 0)::int AS total
              FROM xp_events
             WHERE guild_id = $1 AND type = $2 AND created_at >= $3
             GROUP BY user_id
            """,
            guild_id,
            type_,
            since,
        )
    sorted_rows = sorted(rows, key=lambda r: int(r["total"]), reverse=True)
    for idx, row in enumerate(sorted_rows):
        if row["user_id"] == user_id:
            return {"rank": idx + 1, "xp": int(row["total"])}
    return {"rank": len(sorted_rows) + 1, "xp": 0}


async def set_voice_join_at(
    guild_id: str,
    user_id: str,
    username: str,
    avatar_url: str,
    joined_at: Optional[datetime],
) -> None:
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO guild_users
              (guild_id, user_id, username, avatar_url, voice_join_at)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (guild_id, user_id) DO UPDATE SET
              username = EXCLUDED.username,
              avatar_url = EXCLUDED.avatar_url,
              voice_join_at = EXCLUDED.voice_join_at,
              updated_at = NOW()
            """,
            guild_id,
            user_id,
            username,
            avatar_url,
            joined_at,
        )


def now_utc() -> datetime:
    return datetime.now(timezone.utc)

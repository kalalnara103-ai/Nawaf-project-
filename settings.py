from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .database import get_pool


@dataclass
class GuildSettings:
    guild_id: str
    fuck_enabled: bool = True
    fuck_admin_role_id: Optional[str] = None
    fuck_allowed_role_id: Optional[str] = None
    fuck_messages: List[str] = field(default_factory=list)


_cache: Dict[str, GuildSettings] = {}


def _row_to_settings(row) -> GuildSettings:
    return GuildSettings(
        guild_id=row["guild_id"],
        fuck_enabled=bool(row["fuck_enabled"]),
        fuck_admin_role_id=row["fuck_admin_role_id"],
        fuck_allowed_role_id=row["fuck_allowed_role_id"],
        fuck_messages=list(row["fuck_messages"] or []),
    )


async def get_settings(guild_id: str) -> GuildSettings:
    cached = _cache.get(guild_id)
    if cached is not None:
        return cached
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM guild_settings WHERE guild_id = $1",
            guild_id,
        )
        if row is None:
            row = await conn.fetchrow(
                """
                INSERT INTO guild_settings (guild_id)
                VALUES ($1)
                ON CONFLICT (guild_id) DO UPDATE SET guild_id = EXCLUDED.guild_id
                RETURNING *
                """,
                guild_id,
            )
    settings = _row_to_settings(row)
    _cache[guild_id] = settings
    return settings


async def update_settings(guild_id: str, **patch) -> GuildSettings:
    await get_settings(guild_id)

    columns_map = {
        "fuck_enabled": "fuck_enabled",
        "fuck_admin_role_id": "fuck_admin_role_id",
        "fuck_allowed_role_id": "fuck_allowed_role_id",
        "fuck_messages": "fuck_messages",
    }
    sets = []
    values = []
    for key, value in patch.items():
        col = columns_map.get(key)
        if not col:
            continue
        values.append(value)
        sets.append(f"{col} = ${len(values) + 1}")

    if not sets:
        return _cache[guild_id]

    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""
            UPDATE guild_settings SET {', '.join(sets)}
             WHERE guild_id = $1
             RETURNING *
            """,
            guild_id,
            *values,
        )
    settings = _row_to_settings(row)
    _cache[guild_id] = settings
    return settings

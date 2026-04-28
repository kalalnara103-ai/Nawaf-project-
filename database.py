import os
import asyncpg
from typing import Optional

_pool: Optional[asyncpg.Pool] = None


async def init_pool() -> asyncpg.Pool:
    global _pool
    if _pool is not None:
        return _pool
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL must be set. Did you forget to provision a database?")
    _pool = await asyncpg.create_pool(dsn=dsn, min_size=1, max_size=10)
    await _create_schema(_pool)
    return _pool


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool not initialised. Call init_pool() first.")
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def _create_schema(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_users (
                guild_id           VARCHAR(32) NOT NULL,
                user_id            VARCHAR(32) NOT NULL,
                username           VARCHAR(64) NOT NULL DEFAULT '',
                avatar_url         VARCHAR(512) NOT NULL DEFAULT '',
                text_xp            BIGINT NOT NULL DEFAULT 0,
                voice_xp           BIGINT NOT NULL DEFAULT 0,
                last_text_award_at TIMESTAMPTZ,
                voice_join_at      TIMESTAMPTZ,
                updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (guild_id, user_id)
            );
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS xp_events (
                id         SERIAL PRIMARY KEY,
                guild_id   VARCHAR(32) NOT NULL,
                user_id    VARCHAR(32) NOT NULL,
                type       VARCHAR(8) NOT NULL,
                amount     INTEGER NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS xp_events_guild_created_idx
                ON xp_events (guild_id, created_at);
            """
        )
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS xp_events_user_idx
                ON xp_events (guild_id, user_id, type);
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_settings (
                guild_id              VARCHAR(32) PRIMARY KEY,
                fuck_enabled          BOOLEAN NOT NULL DEFAULT TRUE,
                fuck_admin_role_id    VARCHAR(32),
                fuck_allowed_role_id  VARCHAR(32),
                fuck_messages         TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[]
            );
            """
        )

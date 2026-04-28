import asyncio
import logging
import os
import sys

from bot.client import create_bot
from bot.database import close_pool, init_pool

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("main")


async def run() -> None:
    token = os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        log.error("DISCORD_BOT_TOKEN not set — cannot start the Discord bot.")
        sys.exit(1)

    log.info("Initialising database connection pool...")
    await init_pool()
    log.info("Database ready.")

    client = create_bot()
    try:
        await client.start(token)
    finally:
        await client.close()
        await close_pool()


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("Shutting down (KeyboardInterrupt).")


if __name__ == "__main__":
    main()

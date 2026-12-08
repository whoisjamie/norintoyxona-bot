import asyncio
import os

from dotenv import load_dotenv
from sqlalchemy import text

from src.db.database import engine


async def main() -> int:
    load_dotenv()
    ok = True

    if os.getenv("BOT_TOKEN"):
        print("OK BOT_TOKEN is set")
    else:
        print("FAIL BOT_TOKEN is missing")
        ok = False

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        print("OK database connection")
    except Exception as exc:
        print(f"FAIL database connection: {exc}")
        ok = False

    redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
    print(f"INFO REDIS_URL={redis_url}")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

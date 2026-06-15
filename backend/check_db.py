import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from app.core.config import get_settings

async def main():
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.begin() as c:
        res = await c.execute(text("SELECT id, status FROM proposals ORDER BY created_at DESC LIMIT 5"))
        for row in res.fetchall():
            print(f"ID: {row[0]}, Status: {row[1]}")

if __name__ == "__main__":
    asyncio.run(main())

import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import get_settings

async def migrate():
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.begin() as conn:
        try:
            await conn.execute(text("ALTER TABLE vote_responses ADD COLUMN gender VARCHAR(10)"))
            print("Migration successful")
        except Exception as e:
            print("Migration skipped or failed:", e)

if __name__ == "__main__":
    from sqlalchemy import text
    asyncio.run(migrate())

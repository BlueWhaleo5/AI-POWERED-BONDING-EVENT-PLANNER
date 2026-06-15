import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import get_settings

async def migrate():
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.begin() as conn:
        try:
            await conn.execute(text("ALTER TABLE vote_responses ADD COLUMN voted_date VARCHAR(100)"))
            await conn.execute(text("ALTER TABLE vote_responses ADD COLUMN is_attending BOOLEAN DEFAULT TRUE"))
            await conn.execute(text("ALTER TABLE vote_responses ADD COLUMN dietary_restrictions VARCHAR(255)"))
            await conn.execute(text("ALTER TABLE vote_responses ADD COLUMN shirt_size VARCHAR(10)"))
            await conn.execute(text("ALTER TABLE vote_responses ADD COLUMN plus_ones INTEGER DEFAULT 0"))
            await conn.execute(text("ALTER TABLE vote_responses ALTER COLUMN venue_id DROP NOT NULL"))
            await conn.execute(text("ALTER TABLE vote_responses ALTER COLUMN rating DROP NOT NULL"))
            print("Migration successful")
        except Exception as e:
            print("Migration skipped or failed:", e)

if __name__ == "__main__":
    from sqlalchemy import text
    asyncio.run(migrate())

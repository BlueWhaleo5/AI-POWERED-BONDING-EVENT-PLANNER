import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from app.core.config import get_settings

async def main():
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.begin() as conn:
        await conn.execute(text('DROP TABLE IF EXISTS vote_session_notifications CASCADE'))
    await engine.dispose()

if __name__ == '__main__':
    asyncio.run(main())

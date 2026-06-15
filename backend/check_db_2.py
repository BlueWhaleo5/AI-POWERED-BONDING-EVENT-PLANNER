import asyncio
import json
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from app.core.config import get_settings

async def main():
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.begin() as c:
        res = await c.execute(text("SELECT input_matrix FROM proposals WHERE id='d54c5928-68f6-4bf4-9b07-3b76239d7098'"))
        for row in res.fetchall():
            with open('failed_input.json', 'w', encoding='utf-8') as f:
                json.dump(row[0], f, ensure_ascii=False)

if __name__ == "__main__":
    asyncio.run(main())

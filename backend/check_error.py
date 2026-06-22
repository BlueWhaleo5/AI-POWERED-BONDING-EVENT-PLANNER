import asyncio
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.models import Proposal

async def main():
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Proposal).order_by(Proposal.created_at.desc()).limit(1))
        p = res.scalar_one_or_none()
        if p:
            print(f"Proposal ID: {p.id}")
            print(f"Status: {p.status}")
            print(f"Error: {p.error_message}")
        else:
            print("No proposals found.")

if __name__ == "__main__":
    asyncio.run(main())

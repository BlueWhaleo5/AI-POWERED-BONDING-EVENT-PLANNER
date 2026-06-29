import asyncio
from app.db.session import AsyncSessionLocal
from sqlalchemy import select, update, or_
from app.models.models import Venue

async def fix_data():
    async with AsyncSessionLocal() as db:
        # Fix prices < 10000
        res = await db.execute(select(Venue).where(Venue.price_per_person > 0, Venue.price_per_person < 10000))
        venues = res.scalars().all()
        count_price = 0
        for v in venues:
            v.price_per_person = v.price_per_person * 1000
            count_price += 1
            
        # Fix missing prices (maybe set to a reasonable default or leave as is)
        # The user just said "Địa điểm nào có ***đ thì bạn nâng lên ***,000đ nha"
        
        # Fix tags: 'thuê xe máy' in venue_types or amenities
        res2 = await db.execute(select(Venue))
        venues2 = res2.scalars().all()
        count_tag = 0
        for v in venues2:
            changed = False
            
            types = list(v.venue_types or [])
            if any("thuê xe" in str(t).lower() for t in types):
                types = [t for t in types if "thuê xe" not in str(t).lower()]
                if "service" not in types:
                    types.append("service")
                v.venue_types = types
                changed = True
                
            amenities = list(v.amenities or [])
            if any("thuê xe" in str(a).lower() for a in amenities):
                amenities = [a for a in amenities if "thuê xe" not in str(a).lower()]
                v.amenities = amenities
                changed = True
                
            if changed:
                count_tag += 1
                
        await db.commit()
        with open("fix_log.txt", "w") as f:
            f.write(f"Fixed {count_price} prices and {count_tag} tags")

if __name__ == "__main__":
    asyncio.run(fix_data())

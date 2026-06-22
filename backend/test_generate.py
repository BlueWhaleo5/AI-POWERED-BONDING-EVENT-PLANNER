import asyncio
from app.schemas.schemas import InputMatrix
from app.services.ai.orchestrator import generate_proposal

async def test():
    im = InputMatrix(
        budget_total=5000000,
        team_size=10,
        duration_days=1,
        city="Ho Chi Minh City",
        objectives=["team_bonding"]
    )
    venues = [{"name": "A", "city": "Ho Chi Minh City", "capacity_min": 10, "capacity_max": 100, "price_per_person": 100000, "avg_rating": 4.5}]
    try:
        content = await generate_proposal(im, venues)
        print("Success:", content)
    except Exception as e:
        import traceback
        traceback.print_exc()

asyncio.run(test())

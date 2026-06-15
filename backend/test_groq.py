import asyncio
from app.services.ai.orchestrator import generate_proposal
from app.schemas.schemas import InputMatrix

async def main():
    matrix = InputMatrix(
        budget_total=30000000.0,
        team_size=30,
        city='Nha Trang',
        duration_days=1,
        objectives=['Gắn kết đội ngũ'],
        soft_requirements='5 người ăn chay',
        excluded_activities=[]
    )
    for i in range(1):
        try:
            res = await generate_proposal(matrix, [])
            print(f"Success! Keys: {res.keys()}")
        except Exception as e:
            print(f"Failed: {e}")

if __name__ == "__main__":
    asyncio.run(main())

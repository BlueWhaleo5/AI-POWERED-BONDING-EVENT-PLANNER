import os
import sys

# Add backend directory to path so imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.export import export_to_pdf, export_to_xlsx

dummy_proposal = {
    "title": "Test Proposal",
    "executive_summary": "This is a summary",
    "recommended_venues": [
        {
            "venue_name": "Test Venue",
            "why_recommended": "Good location",
            "estimated_cost": 10000000,
            "highlights": ["Pool", "Garden"]
        }
    ],
    "schedule": [
        {
            "day": 1,
            "timeline": [
                {
                    "time": "08:00",
                    "activity": "Start",
                    "duration_minutes": 60,
                    "estimated_cost": 0
                }
            ]
        }
    ],
    "budget_breakdown": {
        "venue_rental": 10000000,
        "catering": 5000000,
        "activities": 2000000,
        "transportation": 1000000,
        "contingency": 0,
        "total": 18000000
    },
    "activity_suggestions": [],
    "checklist": [
        {
            "timeframe": "7 ngày trước",
            "tasks": ["Chốt danh sách", "Đặt cọc"]
        }
    ],
    "tips": ["Lưu ý 1"],
    "next_steps": ["Ký hợp đồng"]
}

import asyncio

async def run_tests():
    try:
        pdf_stream = await export_to_pdf(dummy_proposal)
        with open("test_export_v2.pdf", "wb") as f:
            f.write(pdf_stream.read())
        print("PDF export successful!")
        
        xlsx_stream = export_to_xlsx(dummy_proposal)
        with open("test_export_v2.xlsx", "wb") as f:
            f.write(xlsx_stream.read())
        print("XLSX export successful!")

    except Exception as e:
        print(f"Export failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(run_tests())

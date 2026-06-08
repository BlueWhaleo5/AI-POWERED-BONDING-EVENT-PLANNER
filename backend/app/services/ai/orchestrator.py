"""
AI Proposal Orchestrator — Powered by Google Gemini Flash (FREE)
Falls back to Groq (Llama 3) if Gemini quota is exceeded.
"""
import json
import time
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from app.core.config import get_settings
from app.schemas.schemas import InputMatrix

settings = get_settings()

SYSTEM_PROMPT = """Bạn là BondAI, một chuyên gia lập kế hoạch teambuilding và sự kiện doanh nghiệp tại Việt Nam.
Nhiệm vụ của bạn là tạo ra một proposal hoàn chỉnh, chuyên nghiệp và thực tế dựa trên thông tin đầu vào.

Luôn trả lời bằng JSON hợp lệ theo đúng schema được yêu cầu. Không trả lời gì ngoài JSON."""

PROPOSAL_TEMPLATE = """
Tạo proposal teambuilding/sự kiện với thông tin sau:

**Ngân sách tổng:** {budget_total:,.0f} VNĐ ({budget_per_person:,.0f} VNĐ/người)
**Số người:** {team_size} người
**Thời gian:** {duration_days} ngày
**Thành phố:** {city}
**Mục tiêu:** {objectives}
**Yêu cầu:** {soft_requirements}
**Loại trừ:** {excluded_activities}

**Địa điểm đang được xem xét (được gợi ý bởi hệ thống):**
{venues_summary}

Trả về JSON theo schema sau:
{{
  "title": "Tên sự kiện gợi ý",
  "executive_summary": "Tóm tắt 2-3 câu về proposal",
  "recommended_venues": [
    {{
      "venue_id": "uuid",
      "venue_name": "Tên địa điểm",
      "why_recommended": "Lý do phù hợp với yêu cầu",
      "estimated_cost": 0,
      "highlights": ["điểm nổi bật 1", "điểm nổi bật 2"]
    }}
  ],
  "schedule": [
    {{
      "day": 1,
      "timeline": [
        {{"time": "08:00", "activity": "...", "duration_minutes": 60, "estimated_cost": 0}}
      ]
    }}
  ],
  "budget_breakdown": {{
    "venue_rental": 0,
    "catering": 0,
    "activities": 0,
    "transportation": 0,
    "contingency": 0,
    "total": 0
  }},
  "activity_suggestions": [
    {{"name": "...", "description": "...", "duration_minutes": 60, "suitable_for": "..."}}
  ],
  "tips": ["Lưu ý quan trọng 1", "Lưu ý 2"],
  "next_steps": ["Bước tiếp theo 1", "Bước 2"]
}}
"""


def _get_primary_llm():
    return ChatGoogleGenerativeAI(
        model=settings.GEMINI_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=0.7,
    )


def _get_fallback_llm():
    return ChatGroq(
        model=settings.GROQ_MODEL,
        groq_api_key=settings.GROQ_API_KEY,
        temperature=0.7,
    )


async def generate_proposal(input_matrix: InputMatrix, venues: list[dict]) -> dict:
    """
    Generate a full proposal using Gemini Flash (free).
    Auto-falls back to Groq if Gemini rate limit is hit.
    """
    start = time.time()

    # Format venues summary for the prompt
    venues_summary = "\n".join([
        f"- {v['name']} ({v['city']}): sức chứa {v['capacity_min']}–{v['capacity_max']} người, "
        f"{v['price_per_person'] or 'N/A'} VNĐ/người, rating {v['avg_rating'] or 'N/A'}/5"
        for v in venues[:5]
    ]) or "Chưa tìm được địa điểm phù hợp, hãy gợi ý địa điểm phổ biến tại thành phố."

    user_prompt = PROPOSAL_TEMPLATE.format(
        budget_total=input_matrix.budget_total,
        budget_per_person=input_matrix.budget_total / max(input_matrix.team_size, 1),
        team_size=input_matrix.team_size,
        duration_days=input_matrix.duration_days,
        city=input_matrix.city,
        objectives=", ".join(input_matrix.objectives) or "team bonding chung",
        soft_requirements=input_matrix.soft_requirements or "Không có yêu cầu đặc biệt",
        excluded_activities=", ".join(input_matrix.excluded_activities) or "Không có",
        venues_summary=venues_summary,
    )

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=user_prompt),
    ]

    # Try Gemini first (free), fallback to Groq
    for llm_factory, name in [(_get_primary_llm, "Gemini"), (_get_fallback_llm, "Groq")]:
        try:
            llm = llm_factory()
            response = await llm.ainvoke(messages)
            raw = response.content.strip()

            # Extract JSON (handle markdown code blocks)
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            proposal = json.loads(raw)
            proposal["_meta"] = {
                "llm_used": name,
                "generation_time_seconds": round(time.time() - start, 2),
            }
            return proposal

        except json.JSONDecodeError:
            # LLM returned non-JSON, try fallback
            continue
        except Exception as e:
            if "quota" in str(e).lower() or "rate" in str(e).lower() or "429" in str(e):
                print(f"⚠️ {name} rate limited, switching to fallback...")
                continue
            raise

    raise RuntimeError("Both Gemini and Groq failed to generate proposal.")

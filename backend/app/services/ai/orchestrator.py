"""
AI Proposal Orchestrator — Powered by Google Gemini Flash
Falls back to Groq (Llama 3) if Gemini quota is exceeded.
"""
import json
import time
import asyncio
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from app.core.config import get_settings
from app.core.dynamic_settings import get_dynamic_settings
from app.schemas.schemas import InputMatrix

settings = get_settings()

# SYSTEM_PROMPT đã được chuyển sang dynamic_settings.json — đọc runtime qua get_dynamic_settings()

PROPOSAL_TEMPLATE = """
Tạo proposal teambuilding/sự kiện với thông tin sau:

**Ngân sách tổng:** {budget_total:,.0f} VNĐ ({budget_per_person:,.0f} VNĐ/người)
**Số người:** {team_size} người
**Thời gian:** {duration_days} ngày
**Thành phố:** {city}
**Mục tiêu:** {objectives}
**Yêu cầu:** {soft_requirements}
**Loại trừ:** {excluded_activities}

**Danh sách Địa điểm khả dụng (với Giá và Loại cụ thể):**
{venues_summary}

LƯU Ý QUAN TRỌNG KHI SẮP XẾP LỊCH TRÌNH VÀ NGÂN SÁCH (BẮT BUỘC TUÂN THỦ 100%):
1. **Lưu trú (Nghỉ dưỡng)**: Chỉ chọn MỘT (1) địa điểm lưu trú duy nhất làm nơi ở cho tất cả các ngày (ví dụ Resort có bãi tắm/hồ bơi).
2. **Không lặp lại**: Địa điểm vui chơi/giải trí và ăn uống của MỖI NGÀY PHẢI KHÁC NHAU. Không lặp lại bất kỳ nhà hàng hay khu vui chơi nào (trừ nơi lưu trú).
3. **Đa dạng hoạt động**: Các ngày khác nhau phải có Timeline khác nhau. Ví dụ: Ngày 1 vui chơi ngoài trời/khám phá; Ngày 2 có thể tổ chức Teambuilding/Gala Dinner NGAY TẠI khuôn viên resort (nếu resort có đủ tiện ích) thay vì phải đi ra ngoài.
4. **Chi tiết Timeline (Tối thiểu 5 hoạt động/ngày)**: Mỗi ngày BẮT BUỘC có ít nhất 5-6 mốc thời gian. ĐẶC BIỆT LƯU Ý:
   - **Ngày đầu tiên**: Buổi sáng là thời gian di chuyển, hãy thêm các "Trạm dừng chân" (ăn sáng/vệ sinh) trên đường đi. Khoảng 12:00 - 14:00 mới tới nơi để ăn trưa và Check-in nhận phòng khách sạn.
   - **Ngày cuối cùng**: Kết thúc các hoạt động vui chơi vào buổi sáng. 12:00 trưa là thời gian Check-out khách sạn, sau đó di chuyển về và ghé trạm dừng chân mua đặc sản/ăn trưa.
   - **Các ngày ở giữa**: Mỗi ngày BẮT BUỘC có ít nhất 5-6 mốc thời gian:
    + Sáng: Ăn sáng
    + Sáng: Hoạt động chung (tham quan/teambuilding)
    + Trưa: Ăn trưa
    + Đầu Chiều (13:00 - 15:00): **Thời gian tự do / Nghỉ ngơi** (để cá nhân/gia đình tự sinh hoạt riêng)
    + Cuối Chiều: Hoạt động vui chơi
    + Tối: Ăn tối / Gala
   Bạn có thể chỉnh giờ nhưng KHÔNG ĐƯỢC THIẾU KHOẢNG NGHỈ TỰ DO giữa ngày.
5. **Nghiêm cấm chọn thêm Bãi biển (Beach)**: Khu nghỉ dưỡng đã bao gồm bãi biển. VÌ VẬY, TUYỆT ĐỐI KHÔNG CHỌN các địa điểm mang tên "Beach" hoặc "Bãi biển" từ danh sách làm nơi vui chơi ngoài trời. Tắm biển/teambuilding bãi biển PHẢI diễn ra tại Resort lưu trú.
6. **Bắt buộc dùng Tên Riêng cho Nhà hàng**: Nếu danh sách gợi ý thiếu nhà hàng, BẠN PHẢI TỰ ĐIỀN TÊN MỘT NHÀ HÀNG CÓ THẬT TẠI ĐỊA PHƯƠNG. KHÔNG dùng các cụm từ mô tả vị trí thay cho tên gọi.
7. **Chi phí chuẩn xác**: Ở phần "estimated_cost" của mỗi hoạt động, TÍNH TOÁN DỰA TRÊN GIÁ CỦA ĐỊA ĐIỂM nhân số người. Nếu hoạt động tự do/nghỉ ngơi/miễn phí, chi phí = 0.
8. **Ngân sách tổng**: Phần budget_breakdown phải tổng hợp chính xác từ các chi phí trong lịch trình.

Trả về JSON theo schema sau (Không trả thêm bất kỳ text nào khác):
{{
  "title": "Chương trình Đi chơi [Địa điểm]",
  "executive_summary": "Tóm tắt 2-3 câu về proposal",
  "recommended_venues": [
    {{
      "venue_id": "id của địa điểm (nếu có, không có để trống hoặc null)",
      "venue_name": "Tên địa điểm (Resort / Nhà hàng / Khu vui chơi)",
      "why_recommended": "Lý do (ghi rõ là nơi lưu trú hay nơi ăn uống/vui chơi)",
      "estimated_cost": 0,
      "highlights": ["điểm nổi bật 1", "điểm nổi bật 2"]
    }}
  ],
  "schedule": [
    {{
      "day": 1,
      "timeline": [
        {{"time": "08:00", "activity": "...", "description": "...", "venue_name": "Tên địa điểm cụ thể", "duration_minutes": 60, "estimated_cost": 0, "tips": ["...", "..."]}}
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
  "checklist": [
    {{"timeframe": "7 ngày trước", "tasks": ["..."]}},
    {{"timeframe": "Trong ngày", "tasks": ["..."]}}
  ],
  "tips": ["...", "..."],
  "next_steps": ["...", "..."]
}}
"""


def _get_primary_llm():
    ds = get_dynamic_settings().get()
    return ChatGoogleGenerativeAI(
        model=ds.gemini_model,
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=ds.llm_temperature,
    )


def _get_fallback_llm():
    ds = get_dynamic_settings().get()
    return ChatGroq(
        model=ds.groq_model,
        groq_api_key=settings.GROQ_API_KEY,
        temperature=ds.llm_temperature,
    )


def align_proposal_budget(proposal: dict, budget_total: float) -> dict:
    """
    Ensure:
    1. The sum of items in the budget breakdown equals 'total'.
    2. The 'total' equals the requested budget_total.
    3. The sum of all timeline items' estimated_cost matches the 'catering' and 'activities' breakdown.
    """
    if "budget_breakdown" not in proposal:
        proposal["budget_breakdown"] = {
            "venue_rental": 0,
            "catering": 0,
            "activities": 0,
            "transportation": 0,
            "contingency": 0,
            "total": 0
        }
    
    bb = proposal["budget_breakdown"]
    for k in ["venue_rental", "catering", "activities", "transportation", "contingency", "total"]:
        if k not in bb or bb[k] is None:
            bb[k] = 0
        else:
            bb[k] = int(bb[k])

    schedule = proposal.get("schedule", [])
    timeline_catering = 0
    timeline_activities = 0

    def is_catering(activity_name: str) -> bool:
        name = (activity_name or "").lower()
        accented = ["ăn", "uống", "bữa", "sáng", "trưa", "tối", "tiệc", "gala", "dinner", "lunch", "breakfast", "catering", "buffet", "nướng", "bbq"]
        if any(kw in name for kw in accented):
            return True
        words = name.split()
        unaccented = ["an", "uong", "bua", "sang", "trua", "toi", "tiec", "nuong"]
        return any(kw in words for kw in unaccented)

    for day in schedule:
        for item in day.get("timeline", []):
            if "estimated_cost" not in item or item["estimated_cost"] is None:
                item["estimated_cost"] = 0
            else:
                item["estimated_cost"] = int(item["estimated_cost"])
            
            cost = item["estimated_cost"]
            if is_catering(item.get("activity", "")):
                timeline_catering += cost
            else:
                timeline_activities += cost

    # Align budget breakdown catering & activities to timeline sums
    bb["catering"] = timeline_catering
    bb["activities"] = timeline_activities

    non_contingency_sum = bb["venue_rental"] + bb["catering"] + bb["activities"] + bb["transportation"]
    
    # Target contingency
    min_contingency = max(int(budget_total * 0.05), 1000000)
    target_non_contingency = int(budget_total - min_contingency)

    if non_contingency_sum > target_non_contingency and non_contingency_sum > 0:
        scale_factor = target_non_contingency / non_contingency_sum
        
        bb["venue_rental"] = int(round(bb["venue_rental"] * scale_factor, -3))
        bb["catering"] = int(round(bb["catering"] * scale_factor, -3))
        bb["activities"] = int(round(bb["activities"] * scale_factor, -3))
        bb["transportation"] = int(round(bb["transportation"] * scale_factor, -3))

        catering_items = []
        activity_items = []
        for day in schedule:
            for item in day.get("timeline", []):
                item["estimated_cost"] = int(round(item["estimated_cost"] * scale_factor, -3))
                if is_catering(item.get("activity", "")):
                    catering_items.append(item)
                else:
                    activity_items.append(item)
                    
        sum_cat = sum(item["estimated_cost"] for item in catering_items)
        if catering_items and sum_cat != bb["catering"]:
            catering_items[-1]["estimated_cost"] += (bb["catering"] - sum_cat)
            
        sum_act = sum(item["estimated_cost"] for item in activity_items)
        if activity_items and sum_act != bb["activities"]:
            activity_items[-1]["estimated_cost"] += (bb["activities"] - sum_act)
            
    bb["contingency"] = int(budget_total - (bb["venue_rental"] + bb["catering"] + bb["activities"] + bb["transportation"]))
    bb["total"] = bb["venue_rental"] + bb["catering"] + bb["activities"] + bb["transportation"] + bb["contingency"]

    return proposal


async def generate_proposal(input_matrix: InputMatrix, venues: list[dict]) -> dict:
    """
    Generate a full proposal using Gemini Flash (free).
    Auto-falls back to Groq if Gemini rate limit is hit.
    Uses dynamic settings for model, temperature, system prompt.
    """
    ds = get_dynamic_settings().get()
    if ds.use_mock_llm:
        await asyncio.sleep(2)  # Simulate network latency
        
        budget_total = input_matrix.budget_total
        days = input_matrix.duration_days
        
        venue_rental = int(round(budget_total * 0.20, -3))
        catering = int(round(budget_total * 0.30, -3))
        activities = int(round(budget_total * 0.20, -3))
        transportation = int(round(budget_total * 0.15, -3))
        contingency = int(budget_total - (venue_rental + catering + activities + transportation))
        
        schedule = []
        catering_so_far = 0
        activities_so_far = 0
        
        for d in range(1, days + 1):
            if d < days:
                b_cost = int(round(catering * 0.20 / days, -3))
                l_cost = int(round(catering * 0.40 / days, -3))
                d_cost = int(round(catering * 0.40 / days, -3))
                act_cost = int(round(activities / days, -3))
                
                catering_so_far += (b_cost + l_cost + d_cost)
                activities_so_far += act_cost
            else:
                b_cost = int(round(catering * 0.20 / days, -3))
                l_cost = int(round(catering * 0.40 / days, -3))
                d_cost = catering - catering_so_far - b_cost - l_cost
                act_cost = activities - activities_so_far

            timeline = [
                {"time": "08:00", "activity": "Ăn sáng tại khách sạn/resort", "venue_name": "Nhà hàng resort", "duration_minutes": 60, "estimated_cost": b_cost},
                {"time": "09:30", "activity": "Hoạt động Teambuilding tập thể", "venue_name": "Khu vực ngoài trời / Bãi biển", "duration_minutes": 150, "estimated_cost": act_cost},
                {"time": "12:00", "activity": "Ăn trưa & Nghỉ ngơi", "venue_name": "Nhà hàng địa phương", "duration_minutes": 90, "estimated_cost": l_cost},
                {"time": "14:30", "activity": "Tham quan tự do & Nghỉ dưỡng", "venue_name": "Khu resort", "duration_minutes": 120, "estimated_cost": 0},
                {"time": "18:00", "activity": "Tiệc tối Gala Dinner & Giao lưu", "venue_name": "Sảnh tiệc chính", "duration_minutes": 180, "estimated_cost": d_cost}
            ]
            
            schedule.append({
                "day": d,
                "timeline": timeline
            })
            
        return {
            "title": f"Chương trình Đi chơi {input_matrix.city}",
            "executive_summary": f"Kế hoạch gắn kết đội ngũ tại {input_matrix.city} được thiết kế tối ưu cho {input_matrix.team_size} người trong {days} ngày với ngân sách {budget_total:,.0f} VNĐ.",
            "recommended_venues": [
                {
                    "venue_id": str(venues[0]["id"]) if venues else "00000000-0000-0000-0000-000000000000",
                    "venue_name": venues[0]["name"] if venues else "Mock Venue",
                    "why_recommended": "MOCK: Không gian rộng rãi, thích hợp tổ chức teambuilding và gala dinner.",
                    "estimated_cost": venue_rental,
                    "highlights": ["Không gian tổ chức teambuilding rộng rãi", "Ẩm thực phong phú, chất lượng cao"]
                }
            ],
            "schedule": schedule,
            "budget_breakdown": {
                "venue_rental": venue_rental,
                "catering": catering,
                "activities": activities,
                "transportation": transportation,
                "contingency": contingency,
                "total": int(budget_total)
            },
            "checklist": [
                {"timeframe": "7 ngày trước sự kiện", "tasks": ["Xác nhận danh sách nhân viên tham gia", "Thanh toán đặt cọc địa điểm"]},
                {"timeframe": "3 ngày trước sự kiện", "tasks": ["Chuẩn bị vật dụng teambuilding", "Kiểm tra phương tiện di chuyển"]},
                {"timeframe": "Trong ngày diễn ra", "tasks": ["Điều phối chương trình theo lịch trình", "Ghi nhận phản hồi và xử lý phát sinh"]}
            ],
            "next_steps": ["Duyệt kế hoạch", "Gửi link khảo sát ý kiến nhân viên"],
            "tips": ["Nên mang theo trang phục thoải mái để chơi teambuilding", "Chuẩn bị thuốc chống say xe cho các thành viên"],
            "_meta": {
                "llm_used": "MOCK",
                "generation_time_seconds": 2.0
            }
        }

    start = time.time()

    # Format venues summary for the prompt (dùng max_venues_per_proposal từ dynamic settings)
    venues_summary = "\n".join([
        f"- ID: {v['id']} | Tên: {v['name']} ({', '.join(v.get('venue_types', [])) if v.get('venue_types') else 'Địa điểm'}) "
        f"| Giá: {v['price_per_person'] or '0'} VNĐ/người | Tiện ích: {', '.join(v.get('amenities', [])[:3]) if v.get('amenities') else 'Đầy đủ tiện nghi'}"
        for v in venues[:ds.max_venues_per_proposal]
    ]) or "Chưa tìm được địa điểm phù hợp từ hệ thống. Hãy tự gợi ý địa điểm thực tế tốt nhất."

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
        SystemMessage(content=ds.system_prompt),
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
            proposal = align_proposal_budget(proposal, input_matrix.budget_total)
            return proposal

        except json.JSONDecodeError:
            # LLM returned non-JSON, try fallback
            continue
        except Exception as e:
            if "quota" in str(e).lower() or "rate" in str(e).lower() or "429" in str(e):
                print(f"[WARNING] {name} rate limited, switching to fallback...")
                continue
            raise

    raise RuntimeError("Both Gemini and Groq failed to generate proposal.")

async def generate_smart_allocation(attendees: list[str], bus_capacity: int = 45) -> dict:
    """
    Use Gemini to intelligently group attendees into hotel rooms and buses.
    """
    ds = get_dynamic_settings().get()
    if ds.use_mock_llm:
        await asyncio.sleep(1)
        
        # Phân loại Nam / Nữ
        nam = [a for a in attendees if "Nam" in a]
        nu = [a for a in attendees if "Nữ" in a]
        
        rooms = []
        room_idx = 101
        
        # Xếp phòng Nam (2 người/phòng)
        for i in range(0, len(nam), 2):
            rooms.append({
                "room_name": f"Phòng {room_idx}",
                "type": "Phòng 2 giường (Nam)",
                "occupants": nam[i:i+2],
                "capacity": 2
            })
            room_idx += 1
            
        # Xếp phòng Nữ (2 người/phòng)
        for i in range(0, len(nu), 2):
            rooms.append({
                "room_name": f"Phòng {room_idx}",
                "type": "Phòng 2 giường (Nữ)",
                "occupants": nu[i:i+2],
                "capacity": 2
            })
            room_idx += 1

        buses = []
        # Xếp xe theo bus_capacity
        for i in range(0, len(attendees), bus_capacity):
            buses.append({
                "bus_name": f"Xe {len(buses) + 1}",
                "type": f"Xe {bus_capacity} chỗ",
                "occupants": attendees[i:i+bus_capacity],
                "capacity": bus_capacity
            })

        return {
            "rooms": rooms,
            "buses": buses,
            "summary": f"Đã xếp {len(rooms)} phòng và {len(buses)} xe bus.",
            "_meta": {"llm_used": "MOCK", "reasoning": "Sử dụng dữ liệu MOCK để test."}
        }

    system_prompt = "Bạn là BondAI, trợ lý thông minh chuyên xếp phòng khách sạn và ghế xe bus cho các chuyến đi chơi công ty tại Việt Nam. Luôn trả về JSON hợp lệ."
    
    user_prompt = f"""
Danh sách người tham gia:
{json.dumps(attendees, ensure_ascii=False)}

Nhiệm vụ:
1. Xếp họ vào các phòng khách sạn (Phòng 2 người hoặc 4 người). TUYỆT ĐỐI không xếp nam và nữ chung phòng dựa vào Giới tính được cung cấp kèm theo tên.
2. Xếp họ lên các chuyến xe bus. Mỗi xe có SỨC CHỨA TỐI ĐA LÀ {bus_capacity} CHỖ. Hãy phân bổ hợp lý nhất.

Trả về cấu trúc JSON chính xác như sau:
{{
  "rooms": [
    {{"room_name": "Phòng 101", "type": "Phòng 2 giường (Nam)", "occupants": ["Nguyễn Văn A", "Trần Văn B"]}}
  ],
  "buses": [
    {{"bus_name": "Xe 1", "type": "Xe 16 chỗ", "occupants": ["Nguyễn Văn A", "Trần Văn B", ...]}}
  ],
  "summary": "Đã xếp x phòng và y xe bus."
}}
"""
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    for llm_factory, name in [(_get_primary_llm, "Gemini"), (_get_fallback_llm, "Groq")]:
        try:
            llm = llm_factory()
            response = await llm.ainvoke(messages)
            raw = response.content.strip()

            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            return json.loads(raw)
        except json.JSONDecodeError:
            continue
        except Exception as e:
            if "quota" in str(e).lower() or "rate" in str(e).lower() or "429" in str(e):
                continue
            raise

    raise RuntimeError("Failed to generate smart allocation.")

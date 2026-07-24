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
Tạo proposal {event_type} với thông tin sau:

**Ngân sách tổng:** {budget_total:,.0f} VNĐ ({budget_per_person:,.0f} VNĐ/người)
**Số người:** {team_size} người
**Thời gian:** {duration_days} ngày
**Thành phố:** {city}
**Mục tiêu:** {objectives}
**Yêu cầu:** {soft_requirements}
**Loại trừ:** {excluded_activities}
**Nhà cung cấp:** {vendors_required}

**Danh sách Địa điểm khả dụng (với Giá và Loại cụ thể):**
{venues_summary}

LƯU Ý QUAN TRỌNG KHI SẮP XẾP LỊCH TRÌNH VÀ NGÂN SÁCH (BẮT BUỘC TUÂN THỦ 100%):
1. **Lưu trú (Nghỉ dưỡng)**: Chỉ chọn MỘT (1) địa điểm lưu trú duy nhất làm nơi ở cho tất cả các ngày. Đối với Sự kiện/Hội thảo, ưu tiên khách sạn/trung tâm hội nghị.
2. **Không lặp lại**: Địa điểm vui chơi/giải trí và ăn uống của MỖI NGÀY PHẢI KHÁC NHAU.
3. **Đa dạng hoạt động**: Dựa trên loại sự kiện ({event_type}), thiết kế Timeline phù hợp. Nếu là Hội thảo, cần có Teabreak, Check-in, Khai mạc. Nếu là Du lịch, tập trung vào Khám phá, Teambuilding.
4. **Chi tiết Timeline (Tối thiểu 5 hoạt động/ngày)**: Mỗi ngày BẮT BUỘC có ít nhất 5-6 mốc thời gian, kể cả thời gian giải lao.
   - **Ngày đầu tiên**: Buổi sáng di chuyển, chiều làm sự kiện/teambuilding.
   - **Ngày cuối cùng**: Check-out lúc 12:00.
   - Bạn có thể chỉnh giờ nhưng KHÔNG ĐƯỢC THIẾU KHOẢNG NGHỈ TỰ DO giữa ngày hoặc TEABREAK.
   - BẮT BUỘC: Mảng `schedule` phải có số phần tử (ngày) chính xác bằng `duration_days` được yêu cầu ({duration_days} ngày). Ví dụ: nếu duration_days = 3 thì mảng schedule phải chứa chính xác 3 phần tử tương ứng với day: 1, day: 2, và day: 3.
5. **Nghiêm cấm chọn thêm Bãi biển (Beach)**: (Nếu là teambuilding biển) Khu nghỉ dưỡng đã bao gồm bãi biển.
6. **BẮT BUỘC dùng Tên Riêng thật cho MỌI Nhà hàng / Địa điểm — KHÔNG ĐƯỢC DÙNG TÊN CHUNG CHUNG**:
   - **CẤM TUYỆT ĐỐI**: "Nhà hàng địa phương", "Địa điểm du lịch", "Khu vui chơi", "Khách sạn/Trung tâm hội nghị", "Nhà hàng XYZ", "Quán ăn ABC", "Resort nổi tiếng", "Sảnh tiệc chính", "Khu vực ngoài trời / Bãi biển", "Địa điểm tham quan"
   - **BẮT BUỘC**: Tìm và điền TÊN THẬT của nhà hàng/địa điểm đang hoạt động tại {city}. Ví dụ: "Nhà hàng Lac Canh", "Tháp Bà Ponagar", "Vinpearl Land Nha Trang", "Quán Bún Chả 34 Đinh Tiên Hoàng".
   - Nếu không chắc tên cụ thể, hãy dùng tên nhà hàng/địa điểm phổ biến và nổi tiếng tại {city} mà bạn biết — KHÔNG ĐƯỢC ĐỂ TRỐNG hoặc dùng tên mô tả chung.
7. **Chi phí chuẩn xác**: Ở phần "estimated_cost", TÍNH TOÁN DỰA TRÊN GIÁ CỦA ĐỊA ĐIỂM nhân số người (tổng chi phí là số nguyên). ĐỒNG THỜI cung cấp thêm "price_note" (chuỗi) diễn giải chi tiết khoảng giá và đơn vị, ví dụ: "500k - 1tr VNĐ / người" hoặc "2tr VNĐ / đêm". Nếu địa điểm không có giá hoặc bạn không có thông tin về giá của họ, BẮT BUỘC ghi price_note = "Báo giá" thay vì "Miễn phí". Chỉ ghi "Miễn phí" cho các địa điểm công cộng như bãi biển công cộng hoặc công viên công cộng thực sự miễn phí vé vào cổng.
7b. **Chi phí lưu trú (QUAN TRỌNG)**: Với hoạt động "Check-in"/"Nhận phòng" trong timeline VÀ với địa điểm lưu trú trong "recommended_venues", "estimated_cost" PHẢI là chi phí của MỘT (1) ĐÊM duy nhất (giá phòng/đêm nhân số phòng cần thiết), KHÔNG được tính gộp cho toàn bộ số đêm ở — hệ thống sẽ tự nhân với số đêm khi tổng hợp ngân sách.
9. **Nhà cung cấp (estimated_vendors) — PHẢI cụ thể, không chung chung**: Với hạng mục xe di chuyển, dùng ĐÚNG loại xe và chi phí đã tính trong lịch trình di chuyển (không tự bịa số khác), và GHI RÕ TÊN 1-2 nhà xe uy tín thật đang hoạt động tại {city} phù hợp quy mô đoàn (ví dụ Phương Trang/FUTA, Thành Bưởi, Kumho Samco, Hoa Mai, Phương Trinh — chọn hãng thực sự có tuyến/chi nhánh gần {city}) trong trường "notes", kèm lưu ý đây là gợi ý tham khảo cần liên hệ xác nhận giá thực tế. Với các vendor khác (MC, âm thanh ánh sáng, nhiếp ảnh, trang trí...), chỉ thêm khi thực sự cần thiết cho loại sự kiện, ước tính chi phí theo thị trường Việt Nam hiện tại (không để 0 nếu có nhu cầu), KHÔNG bịa tên công ty cụ thể cho các hạng mục này (ghi loại hình dịch vụ, không ghi tên riêng công ty không xác thực được).
10. **GỢI Ý ĐỊA ĐIỂM TƯƠNG ĐỒNG BỔ SUNG (activity_suggestions) — BẮT BUỘC KHÁC LỊCH TRÌNH**: Mảng `activity_suggestions` BẮT BUỘC chứa từ 5 đến 8 địa điểm TÊN THẬT có thật tại {city} TƯƠNG ĐỒNG VỚI CÁC ĐỊA ĐIỂM TRONG LỊCH TRÌNH NHƯNG KHÔNG ĐƯỢC TRÙNG VỚI LỊCH TRÌNH (bao gồm 2 resort/khách sạn thay thế, 3 nhà hàng/quán ăn nổi tiếng thay thế, 3 địa điểm vui chơi/tham quan/teambuilding thay thế). Mỗi địa điểm có "name" (tên thật), "type" (Lưu trú/Ăn uống/Vui chơi), "description" (lý do tương đồng), "estimated_cost" (VNĐ/người), "price_note".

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
      "price_note": "Khoảng giá và đơn vị",
      "highlights": ["điểm nổi bật 1", "điểm nổi bật 2"]
    }}
  ],
  "schedule": [
    {{
      "day": 1,
      "timeline": [
        {{"time": "08:00", "activity": "...", "description": "...", "venue_name": "Tên địa điểm cụ thể", "duration_minutes": 60, "estimated_cost": 0, "price_note": "...", "tips": ["...", "..."]}}
      ]
    }}
  ],
  "budget_breakdown": {{
    "venue_rental": 0,
    "catering": 0,
    "activities": 0,
    "transportation": 0,
    "vendors": 0,
    "contingency": 0,
    "total": 0
  }},
  "estimated_vendors": [
    {{"type": "Ví dụ: Xe 45 chỗ / MC / Loa đài", "estimated_cost": 0, "price_note": "...", "notes": "..."}}
  ],
  "activity_suggestions": [
    {{"name": "...", "description": "...", "duration_minutes": 120, "estimated_cost": 0, "price_note": "...", "suitable_for": "..."}}
  ],
  "checklist": [
    {{"timeframe": "7 ngày trước", "tasks": ["..."]}},
    {{"timeframe": "Trong ngày", "tasks": ["..."]}}
  ],
  "tips": ["...", "..."],
  "next_steps": ["...", "..."]
}}
"""


def _is_rate_limit_error(e: Exception) -> bool:
    """Detect rate-limit/quota errors without matching unrelated substrings like 'generate' or 'duplicate'."""
    msg = str(e).lower()
    return "429" in msg or "quota" in msg or "rate limit" in msg or "rate_limit" in msg or "resourceexhausted" in msg


def _get_primary_llm():
    ds = get_dynamic_settings().get()
    return ChatGoogleGenerativeAI(
        model=ds.gemini_model,
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=ds.llm_temperature,
        max_retries=0,
    )


def _get_fallback_llm():
    ds = get_dynamic_settings().get()
    return ChatGroq(
        model=ds.groq_model,
        groq_api_key=settings.GROQ_API_KEY,
        temperature=ds.llm_temperature,
        max_retries=1,
    )


def _build_baseline_checklist(team_size: int, duration_days: int) -> list[dict]:
    """
    A deterministic organizer-logistics checklist that's always correct
    regardless of what the LLM produces — the LLM's checklist output used to
    be the ONLY source (pure freeform text with no grounding), so quality
    swung wildly with the model's mood. This backbone guarantees the basics
    (RSVP, deposits, transport confirmation, settlement) are never missing;
    `_merge_checklist` layers the LLM's event-specific tasks on top of it.
    """
    sections = [
        {
            "timeframe": "2 tuần trước sự kiện",
            "tasks": [
                "Chốt danh sách nhân viên tham gia và gửi form khảo sát RSVP",
                "Đặt cọc địa điểm lưu trú/tổ chức chính",
                f"Liên hệ nhà xe xác nhận số lượng và loại xe phù hợp cho {team_size} người",
            ],
        },
        {
            "timeframe": "1 tuần trước sự kiện",
            "tasks": [
                "Xác nhận thực đơn và số suất ăn với nhà hàng/khách sạn theo số người RSVP thực tế",
                "Tổng hợp yêu cầu đặc biệt (ăn chay, dị ứng, sức khỏe) từ kết quả khảo sát",
                "Xếp phòng khách sạn và danh sách xe theo kết quả bình chọn",
            ],
        },
        {
            "timeframe": "1-2 ngày trước sự kiện",
            "tasks": [
                "Gửi lịch trình chi tiết và thông tin điểm hẹn cho toàn bộ nhân viên",
                "Chuẩn bị quỹ tiền mặt dự phòng cho chi phí phát sinh tại chỗ",
            ],
        },
        {
            "timeframe": "Trong ngày diễn ra",
            "tasks": [
                "Điểm danh nhân viên tại điểm tập trung trước giờ khởi hành",
                "Điều phối chương trình theo đúng lịch trình, phân công người phụ trách từng mốc",
                "Ghi nhận sự cố/phản hồi phát sinh để xử lý kịp thời",
            ],
        },
        {
            "timeframe": "Sau sự kiện",
            "tasks": [
                "Thanh toán/quyết toán chi phí với các nhà cung cấp",
                "Gửi khảo sát đánh giá mức độ hài lòng cho nhân viên",
                "Tổng hợp báo cáo chi phí thực tế so với ngân sách dự kiến",
            ],
        },
    ]
    if duration_days > 1:
        sections[3]["tasks"].append("Chuẩn bị danh sách phân bổ phòng nghỉ và nhắc giờ trả phòng ngày cuối")
    return sections


def _merge_checklist(llm_checklist: list, baseline: list) -> list:
    """Keep the baseline sections as the backbone (always present, never
    hallucinated), and layer the LLM's tasks on top: merged into the matching
    timeframe when one exists, or added as its own extra section (preserving
    genuinely event-specific additions like "Chuẩn bị bài phát biểu khai mạc")."""
    merged = [{"timeframe": s["timeframe"], "tasks": list(s["tasks"])} for s in baseline]
    known_timeframes = {s["timeframe"]: s for s in merged}
    for llm_section in llm_checklist or []:
        tf = (llm_section or {}).get("timeframe")
        tasks = (llm_section or {}).get("tasks") or []
        if not tf or not tasks:
            continue
        target = known_timeframes.get(tf)
        if target is None:
            new_section = {"timeframe": tf, "tasks": []}
            merged.append(new_section)
            known_timeframes[tf] = new_section
            target = new_section
        existing_lower = {t.lower() for t in target["tasks"]}
        for task in tasks:
            if task and task.lower() not in existing_lower:
                target["tasks"].append(task)
                existing_lower.add(task.lower())
    return merged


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
    
    # 1. Clean up schedule costs based on user rules:
    # - Only "check-in" or "nhận phòng" hotel activity has the hotel rate.
    # - Other hotel activities have 0 cost.
    # - Transportation has the estimated vehicle rental cost, and others are 0.
    
    accommodation_name = ""
    for v in proposal.get("recommended_venues", []):
        is_hotel = v.get("ota_supported") or any(kw in v.get("why_recommended", "").lower() for kw in ["lưu trú", "luu tru", "nghỉ", "nghi", "khách sạn", "khach san", "hotel", "resort", "homestay"])
        if is_hotel:
            accommodation_name = v.get("venue_name", "")
            break
            
    team_size = max(int(proposal.get("input_matrix", {}).get("team_size") or 1), 1)
    duration_days = max(int(proposal.get("input_matrix", {}).get("duration_days") or 1), 1)
    
    def estimate_transport_cost(size: int, days: int) -> tuple[str, int]:
        # Round-trip coach ticket fare (Phương Trang/FUTA/Thành Bưởi-tier), per
        # seat, one-way — the real market price for small/medium groups on a
        # covered route, not a private-vehicle rental fee. For groups too
        # small or too large to comfortably ride shared coach seats, fall
        # back to chartering a whole vehicle instead — but that's a ONE-TIME
        # round-trip charter, not a per-day rental (a previous version added
        # 1,500,000₫ for every extra day of the trip, which alone could
        # dwarf the entire transport budget on a 3+ day trip).
        TICKET_FARE_ONE_WAY = 150_000

        if size <= 4:
            # Too small to be worth booking individual coach seats — a
            # private car round trip is simpler and comparable in price.
            v_type = "Xe riêng 4-7 chỗ (thuê khứ hồi)"
            base = 1_200_000
        elif size <= 16:
            v_type = "Vé xe khách ghép (Phương Trang/FUTA/Thành Bưởi...)"
            base = size * TICKET_FARE_ONE_WAY * 2  # round trip
        elif size <= 29:
            v_type = "Xe 29 chỗ (thuê nguyên chuyến khứ hồi)"
            base = 7_000_000
        elif size <= 45:
            v_type = "Xe 45 chỗ (thuê nguyên chuyến khứ hồi)"
            base = 11_000_000
        else:
            coaches = (size // 45) + (1 if size % 45 > 0 else 0)
            v_type = f"{coaches} xe 45 chỗ (thuê nguyên chuyến khứ hồi)"
            base = coaches * 11_000_000

        # Local transfers between venues during multi-day trips — only
        # relevant for chartered-bus tiers (16+ pax); smaller/coach-ticket
        # groups typically use taxi/Grab locally, already covered under
        # "activities". Modest per-day allowance, not a repeat full fare.
        total = base
        if days > 1 and size > 16:
            total += (days - 1) * 400_000
        return v_type, int(total)

    vehicle_type, transport_cost = estimate_transport_cost(team_size, duration_days)
    found_transport = False
    
    for day in schedule:
        for item in day.get("timeline", []):
            if "estimated_cost" not in item or item["estimated_cost"] is None:
                item["estimated_cost"] = 0
            else:
                item["estimated_cost"] = int(item["estimated_cost"])
            
            activity = item.get("activity", "").lower()
            v_name = item.get("venue_name", "")
            
            # Rule for Transportation
            if any(kw in activity for kw in ["di chuyển", "di chuyen", "đón đoàn", "don doan"]):
                if not found_transport:
                    item["estimated_cost"] = transport_cost
                    item["price_note"] = f"Thuê {vehicle_type}"
                    found_transport = True
                else:
                    item["estimated_cost"] = 0
                    item["price_note"] = "Bao gồm trong xe đưa đón"
                    
            # Rule for Hotel activities
            elif accommodation_name and (v_name == accommodation_name or accommodation_name.lower() in activity):
                if any(kw in activity for kw in ["check-in", "check in", "nhận phòng", "nhan phong"]):
                    # Keep hotel cost as is
                    pass
                else:
                    # Other activities at the hotel should have 0 cost
                    item["estimated_cost"] = 0
                    item["price_note"] = "Bao gồm trong phòng"

    timeline_catering = 0
    timeline_activities = 0
    timeline_venue_rental = 0

    # ── Market-rate catering reference prices (VNĐ/person) ─────────────────
    # Based on typical Vietnam market: resort/hotel breakfast buffet, set lunch,
    # dinner/gala. Adjusted by event type — conference often has teabreak instead
    # of full breakfast; gala skews heavier on dinner.
    _CATERING_REF = {
        # (breakfast, lunch, dinner/gala_dinner) per person
        "default":     (80_000,  180_000,  280_000),
        "teambuilding":(80_000,  180_000,  280_000),
        "conference":  (60_000,  160_000,  250_000),  # lighter breakfast, teabreak only
        "gala":        (0,        200_000,  450_000),  # gala = no breakfast, heavier dinner
        "workshop":    (60_000,  150_000,  200_000),
        "training":    (60_000,  150_000,  200_000),
    }
    event_type_key = str(proposal.get("input_matrix", {}).get("event_type") or "default").lower()
    ref_prices = _CATERING_REF.get(event_type_key, _CATERING_REF["default"])
    breakfast_price, lunch_price, dinner_price = ref_prices

    def is_catering(activity_name: str) -> bool:
        name = (activity_name or "").lower()
        accented = ["ăn", "uống", "bữa", "sáng", "trưa", "tối", "tiệc", "gala", "dinner", "lunch", "breakfast", "catering", "buffet", "nướng", "bbq"]
        if any(kw in name for kw in accented):
            return True
        words = name.split()
        unaccented = ["an", "uong", "bua", "sang", "trua", "toi", "tiec", "nuong"]
        return any(kw in words for kw in unaccented)

    def is_accommodation(activity_name: str) -> bool:
        name = (activity_name or "").lower()
        keywords = ["check-in", "check in", "nhận phòng", "nhan phong"]
        return any(kw in name for kw in keywords)

    def _meal_type(activity_name: str) -> str:
        """Classify a catering timeline item as breakfast/lunch/dinner."""
        name = (activity_name or "").lower()
        if any(k in name for k in ["sáng", "breakfast", "sang ", "bua sang"]):
            return "breakfast"
        if any(k in name for k in ["trưa", "lunch", "trua ", "bua trua"]):
            return "lunch"
        # default to dinner for gala/tiệc/tối/dinner
        return "dinner"

    # Count actual meal occurrences in the timeline to compute the catering floor
    meal_counts = {"breakfast": 0, "lunch": 0, "dinner": 0}
    catering_items_raw: list[dict] = []

    for day in schedule:
        for item in day.get("timeline", []):
            cost = item["estimated_cost"]
            activity = item.get("activity", "")
            if is_catering(activity):
                timeline_catering += cost
                mtype = _meal_type(activity)
                meal_counts[mtype] += 1
                catering_items_raw.append(item)
            elif is_accommodation(activity):
                timeline_venue_rental += cost
            else:
                # Do not count transport items under activities
                if any(kw in activity.lower() for kw in ["di chuyển", "di chuyen", "đón đoàn", "don doan"]):
                    pass
                else:
                    timeline_activities += cost

    # ── Catering floor: minimum realistic spend based on actual meal count ──
    # If AI generates costs much lower than market rate (e.g. 50k/person for
    # a gala dinner of 100 people), floor it up so the plan stays credible.
    catering_floor = (
        meal_counts["breakfast"] * breakfast_price * team_size
        + meal_counts["lunch"]    * lunch_price    * team_size
        + meal_counts["dinner"]   * dinner_price   * team_size
    )

    if catering_floor > 0 and timeline_catering < catering_floor:
        # AI underestimated catering — rescale all catering timeline items up
        # proportionally so the individual line items still sum correctly.
        scale = catering_floor / max(timeline_catering, 1)
        for item in catering_items_raw:
            item["estimated_cost"] = max(int(round(item["estimated_cost"] * scale, -3)), 0)
        # Fix rounding drift: last catering item absorbs the remainder
        if catering_items_raw:
            drift = catering_floor - sum(i["estimated_cost"] for i in catering_items_raw)
            catering_items_raw[-1]["estimated_cost"] = max(
                catering_items_raw[-1]["estimated_cost"] + drift, 0
            )
        timeline_catering = catering_floor

    # ── Catering ceiling: cap over-inflated AI estimates ───────────────────
    # AI sometimes assigns 1M+/person/meal which is luxury hotel pricing.
    # Ceiling = catering_floor × 2.5 (allows premium dining) but never more
    # than 45% of total budget (food alone should not eat half the trip).
    if catering_floor > 0:
        catering_ceiling = min(int(catering_floor * 2.5), int(budget_total * 0.45))
    else:
        # Fallback ceiling: 40% of budget when meal count is unknown
        catering_ceiling = int(budget_total * 0.40)

    if timeline_catering > catering_ceiling > 0:
        # AI over-estimated catering — rescale all catering timeline items DOWN
        scale = catering_ceiling / max(timeline_catering, 1)
        for item in catering_items_raw:
            item["estimated_cost"] = max(int(round(item["estimated_cost"] * scale, -3)), 0)
        if catering_items_raw:
            drift = catering_ceiling - sum(i["estimated_cost"] for i in catering_items_raw)
            catering_items_raw[-1]["estimated_cost"] = max(
                catering_items_raw[-1]["estimated_cost"] + drift, 0
            )
        timeline_catering = catering_ceiling

    # Align budget breakdown catering & activities to timeline sums
    bb["catering"] = timeline_catering
    bb["activities"] = timeline_activities
    # Transportation is deterministically computed above (estimate_transport_cost)
    # and force-written into the timeline item — sync the breakdown to match
    # instead of leaving whatever figure the LLM originally guessed.
    bb["transportation"] = transport_cost

    # Fallback to recommended_venues if timeline has no accommodation cost
    if timeline_venue_rental == 0:
        for v in proposal.get("recommended_venues", []):
            is_hotel = v.get("ota_supported") or any(kw in v.get("why_recommended", "").lower() for kw in ["lưu trú", "luu tru", "nghỉ", "nghi", "khách sạn", "khach san", "hotel", "resort", "homestay"])
            if is_hotel:
                timeline_venue_rental = int(v.get("estimated_cost") or 0)
                break
                
    bb["venue_rental"] = timeline_venue_rental * max(max(int(proposal.get("input_matrix", {}).get("duration_days") or 1) - 1, 1), 1)

    # Hard cap: accommodation/venue alone should never eat most of the budget
    # — a venue that costs 80-90% of the total leaves nothing for food or
    # activities, which isn't a usable plan even if the math "balances".
    # Trim any overflow here (before the delta-redistribution below, which
    # otherwise treats venue_rental as the last resort to touch).
    max_venue_rental = int(budget_total * 0.45)
    if bb["venue_rental"] > max_venue_rental > 0:
        bb["venue_rental"] = max_venue_rental
        # Keep the schedule's own check-in/accommodation line items in sync
        # with the capped total, so the breakdown and the itemized timeline
        # don't disagree on what the venue actually costs.
        daily_rental = int(bb["venue_rental"] / duration_days)
        for day in schedule:
            for item in day.get("timeline", []):
                if is_accommodation(item.get("activity", "")):
                    item["estimated_cost"] = daily_rental

    non_contingency_sum = bb["venue_rental"] + bb["catering"] + bb["activities"] + bb["transportation"]

    # Contingency must stay a genuine buffer, not a dumping ground: at least
    # 5% but never more than 20% of the total budget. If the schedule badly
    # under- or over-allocates, redistribute the real spending categories to
    # hit that band instead of stuffing the shortfall into "contingency" — a
    # plan that's 80%+ "buffer" reads as broken, not smart.
    min_contingency = min(max(int(budget_total * 0.05), 1000000), int(budget_total))
    max_contingency = min(max(int(budget_total * 0.20), min_contingency), int(budget_total))
    target_high = max(int(budget_total - min_contingency), 0)
    target_low = max(int(budget_total - max_contingency), 0)

    delta = 0
    if non_contingency_sum > target_high and non_contingency_sum > 0:
        delta = target_high - non_contingency_sum  # negative: need to trim spending
    elif non_contingency_sum < target_low and non_contingency_sum > 0:
        delta = target_low - non_contingency_sum  # positive: need to inject more spending

    if delta != 0:
        old_catering = bb["catering"]
        old_activities = bb["activities"]
        old_venue_rental = bb["venue_rental"]

        # Redistribute the shortfall/surplus across venue_rental / catering /
        # activities in priority order. Transportation is left untouched — it's
        # a deterministic vehicle-rental estimate (estimate_transport_cost
        # above), not a figure that should balloon or shrink along with
        # everything else.
        #
        # - Need MORE money (delta > 0): pour it into catering/activities
        #   first (better food, more activities) — venue_rental only absorbs
        #   what's left. Uniformly scaling every category by the same factor
        #   (the old approach) hits venue_rental hardest in absolute terms
        #   since it's usually the single largest line item, which reads as
        #   "the hotel got randomly 15x more expensive" rather than a
        #   deliberate upgrade.
        # - Need LESS money (delta < 0): trim activities first, then
        #   catering, and touch venue_rental last — cutting accommodation is
        #   the most disruptive change (may force re-picking a hotel
        #   entirely), so it's the last resort.
        order = ["catering", "activities", "venue_rental"] if delta > 0 else ["activities", "catering", "venue_rental"]
        weights = [0.5, 0.35, 0.15]

        shares = {cat: int(round(delta * w, -3)) for cat, w in zip(order, weights)}
        shares[order[0]] += delta - sum(shares.values())  # rounding remainder

        carry = 0  # unmet cut (category hit 0 before absorbing its full share) rolls to the next one
        for cat in order:
            new_val = bb[cat] + shares[cat] + carry
            carry = min(new_val, 0)
            bb[cat] = max(new_val, 0)
        # If carry is still nonzero here, all three categories are already at
        # 0 — nothing left to trim. contingency (the plug, below) absorbs it.

        def _rescale_items(items: list, old_total: int, new_total: int) -> None:
            """Re-scale a category's timeline items using ITS OWN before/after
            ratio (not one factor shared across every category), then force
            the last item to absorb any rounding drift so the items still sum
            exactly to the category total."""
            if not items or old_total == new_total:
                return
            if old_total > 0:
                ratio = new_total / old_total
                for item in items:
                    item["estimated_cost"] = int(round(item["estimated_cost"] * ratio, -3))
            else:
                share = int(round(new_total / len(items), -3))
                for item in items:
                    item["estimated_cost"] = share
            drift = new_total - sum(item["estimated_cost"] for item in items)
            if drift:
                items[-1]["estimated_cost"] += drift

        catering_items, activity_items, accommodation_items = [], [], []
        for day in schedule:
            for item in day.get("timeline", []):
                activity_name = item.get("activity", "")
                if is_catering(activity_name):
                    catering_items.append(item)
                elif is_accommodation(activity_name):
                    accommodation_items.append(item)
                elif not any(kw in activity_name.lower() for kw in ["di chuyển", "di chuyen", "đón đoàn", "don doan"]):
                    activity_items.append(item)

        _rescale_items(catering_items, old_catering, bb["catering"])
        _rescale_items(activity_items, old_activities, bb["activities"])

        if old_venue_rental != bb["venue_rental"]:
            daily_rental = int(bb["venue_rental"] / duration_days)
            for item in accommodation_items:
                item["estimated_cost"] = daily_rental

    bb["contingency"] = int(budget_total - (bb["venue_rental"] + bb["catering"] + bb["activities"] + bb["transportation"]))
    bb["total"] = bb["venue_rental"] + bb["catering"] + bb["activities"] + bb["transportation"] + bb["contingency"]

    proposal["checklist"] = _merge_checklist(
        proposal.get("checklist"),
        _build_baseline_checklist(team_size, duration_days),
    )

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
        team_size = max(input_matrix.team_size, 1)
        event_type_key = (input_matrix.event_type or "teambuilding").lower()

        # ── Realistic catering estimate based on actual meal count ──────────
        # Mock schedule: 1 breakfast + 1 lunch + 1 dinner per day.
        # Day 1 has no breakfast (travel day); last day has no dinner (check-out).
        _CATERING_REF_MOCK = {
            "teambuilding": (80_000,  180_000,  280_000),
            "conference":   (60_000,  160_000,  250_000),
            "gala":         (0,        200_000,  450_000),
            "workshop":     (60_000,  150_000,  200_000),
            "training":     (60_000,  150_000,  200_000),
        }
        b_ref, l_ref, d_ref = _CATERING_REF_MOCK.get(event_type_key, (80_000, 180_000, 280_000))

        breakfasts = max(days - 1, 0)   # Day 1 = travel, no breakfast
        lunches    = days
        dinners    = max(days - 1, 0)   # Last day check-out, no dinner
        if event_type_key == "gala":     # Gala = single-day dinner focus
            breakfasts, lunches, dinners = 0, max(days - 1, 0), days

        catering = max(
            int((breakfasts * b_ref + lunches * l_ref + dinners * d_ref) * team_size),
            int(budget_total * 0.15),   # Safety floor: at least 15% no matter what
        )

        # ── Transport (same deterministic formula as align_proposal_budget) ─
        def _mock_transport(size: int, d: int) -> int:
            if size <= 4:   base = 1_200_000
            elif size <= 16: base = size * 150_000 * 2
            elif size <= 29: base = 7_000_000
            elif size <= 45: base = 11_000_000
            else:            base = ((size // 45) + (1 if size % 45 else 0)) * 11_000_000
            return base + ((d - 1) * 400_000 if d > 1 and size > 16 else 0)

        transportation = _mock_transport(team_size, days)

        # ── Venue rental: cap at 40% of remaining budget after transport ────
        remaining = max(budget_total - transportation - catering, 0)
        venue_rental = min(int(round(remaining * 0.40, -3)), int(budget_total * 0.35))

        # ── Activities: what's left after the above, before contingency ─────
        activities = max(
            int(budget_total - venue_rental - catering - transportation) - int(budget_total * 0.10),
            int(budget_total * 0.05),  # at least 5%
        )
        contingency = int(budget_total - (venue_rental + catering + activities + transportation))
        # Clamp contingency to [5%, 20%] band; adjust activities as needed
        min_cont = int(budget_total * 0.05)
        max_cont = int(budget_total * 0.20)
        if contingency < min_cont:
            activities = max(activities - (min_cont - contingency), 0)
            contingency = min_cont
        elif contingency > max_cont:
            activities += contingency - max_cont
            contingency = max_cont

        schedule = []
        catering_so_far = 0
        activities_so_far = 0

        for d in range(1, days + 1):
            # Per-day catering: weighted meal split based on which meals happen this day
            day_b = b_ref * team_size if (d > 1 and event_type_key != "gala") else 0
            day_l = l_ref * team_size
            day_d = d_ref * team_size if (d < days and event_type_key != "conference") else 0
            if event_type_key == "gala":
                day_b, day_l, day_d = 0, (l_ref * team_size if d < days else 0), d_ref * team_size

            b_cost = int(round(day_b, -3))
            l_cost = int(round(day_l, -3))
            if d < days:
                d_cost = int(round(day_d, -3))
                catering_so_far += (b_cost + l_cost + d_cost)
                act_cost = int(round(activities / days, -3))
                activities_so_far += act_cost
            else:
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
            "estimated_vendors": [
                {"type": "Xe đưa đón (MOCK)", "estimated_cost": transportation, "price_note": "Đã bao gồm trong ngân sách di chuyển", "notes": "MOCK: Liên hệ nhà xe địa phương để xác nhận giá thực tế."}
            ],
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

    # Format venues summary for the prompt with smart price fallbacks (dùng max_venues_per_proposal từ dynamic settings)
    formatted_venues = []
    for v in venues[:ds.max_venues_per_proposal]:
        price_val = v.get('price_per_person')
        v_types = [vt.lower() for vt in v.get('venue_types', [])]
        
        if price_val and price_val > 0:
            price_desc = f"{price_val:,.0f} VNĐ/người"
        else:
            # Smart range fallback for LLM context so it doesn't think restaurants/hotels are free
            if any(kw in "".join(v_types) for kw in ["restaurant", "cafe", "food", "dining"]):
                price_desc = "150.000 - 350.000 VNĐ/người"
            elif any(kw in "".join(v_types) for kw in ["hotel", "resort", "homestay"]):
                price_desc = "1.000.000 - 2.500.000 VNĐ/đêm"
            else:
                price_desc = "Báo giá"
        formatted_venues.append(
            f"- ID: {v['id']} | Tên: {v['name']} ({', '.join(v.get('venue_types', [])) if v.get('venue_types') else 'Địa điểm'}) "
            f"| Giá: {price_desc} | Tiện ích: {', '.join(v.get('amenities', [])[:3]) if v.get('amenities') else 'Đầy đủ tiện nghi'}"
        )
    venues_summary = "\n".join(formatted_venues) or "Chưa tìm được địa điểm phù hợp từ hệ thống. Hãy tự gợi ý địa điểm thực tế tốt nhất."

    # Per-meal price caps to inject into the prompt — derived from budget/person/day
    # so AI knows how expensive a meal can realistically be for THIS trip.
    budget_per_person = input_matrix.budget_total / max(input_matrix.team_size, 1)
    budget_per_person_per_day = budget_per_person / max(input_matrix.duration_days, 1)
    # Meal cap: dinner/lunch at most 25% of daily per-person budget, breakfast 10%
    meal_cap_per_person = int(min(budget_per_person_per_day * 0.25, 500_000))
    breakfast_cap = int(min(budget_per_person_per_day * 0.10, 150_000))

    user_prompt = PROPOSAL_TEMPLATE.format(
        event_type=input_matrix.event_type,
        budget_total=input_matrix.budget_total,
        budget_per_person=budget_per_person,
        team_size=input_matrix.team_size,
        duration_days=input_matrix.duration_days,
        city=input_matrix.city,
        objectives=", ".join(input_matrix.objectives) or "team bonding chung",
        soft_requirements=input_matrix.soft_requirements or "Không có yêu cầu đặc biệt",
        excluded_activities=", ".join(input_matrix.excluded_activities) or "Không có",
        vendors_required=", ".join(input_matrix.vendors_required) or "Chưa xác định",
        venues_summary=venues_summary,
        meal_cap_per_person=meal_cap_per_person,
        breakfast_cap=breakfast_cap,
    )

    messages = [
        SystemMessage(content=ds.system_prompt),
        HumanMessage(content=user_prompt),
    ]

    # Try Groq first (fast, reliable free tier), then Gemini
    for llm_factory, name in [(_get_fallback_llm, "Groq"), (_get_primary_llm, "Gemini")]:
        try:
            llm = llm_factory()
            response = await asyncio.wait_for(llm.ainvoke(messages), timeout=15.0)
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

        except (json.JSONDecodeError, asyncio.TimeoutError) as e:
            print(f"[WARNING] {name} timed out or returned invalid JSON ({type(e).__name__}), switching to fallback...")
            continue
        except Exception as e:
            if _is_rate_limit_error(e):
                print(f"[WARNING] {name} rate limited, switching to fallback...")
                continue
            print(f"[WARNING] {name} failed with error: {e}, attempting fallback...")
            continue

    # Safety Fallback: If both LLMs fail/timeout, generate structured mock proposal & align budget
    print("[INFO] Fallback to deterministic template proposal generation.")
    mock_matrix = input_matrix.model_dump() if hasattr(input_matrix, "model_dump") else dict(input_matrix)
    ds_save = ds.use_mock_llm
    try:
        ds.use_mock_llm = True
        return await generate_proposal(input_matrix, venues)
    finally:
        ds.use_mock_llm = ds_save


async def generate_smart_allocation(attendees: list[dict], bus_capacity: int = 45) -> dict:
    """
    Use Gemini to intelligently group attendees into hotel rooms and buses.

    `attendees` is a list of {"name": str, "gender": str | None} — gender is
    "Nam", "Nữ", or None/missing (RSVP left it blank).
    """
    ds = get_dynamic_settings().get()
    all_names = [a["name"] for a in attendees]
    if ds.use_mock_llm:
        await asyncio.sleep(1)

        # Exact-match classification on the structured gender field — NOT a
        # substring test on a formatted "Name (gender)" string, which used to
        # misfire on names containing "Nam"/"Nữ" as a syllable. Attendees with
        # no gender on file get their own labeled room bucket instead of being
        # silently dropped from every room.
        nam = [a["name"] for a in attendees if a.get("gender") == "Nam"]
        nu = [a["name"] for a in attendees if a.get("gender") == "Nữ"]
        unspecified = [a["name"] for a in attendees if a.get("gender") not in ("Nam", "Nữ")]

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

        # Khách chưa khai giới tính: vẫn được xếp phòng, gắn nhãn rõ ràng để
        # người tổ chức biết cần liên hệ xác nhận trước khi chốt phòng thật.
        for i in range(0, len(unspecified), 2):
            rooms.append({
                "room_name": f"Phòng {room_idx}",
                "type": "Phòng 2 giường (Chưa rõ giới tính — cần xác nhận)",
                "occupants": unspecified[i:i+2],
                "capacity": 2
            })
            room_idx += 1

        buses = []
        # Xếp xe theo bus_capacity
        for i in range(0, len(all_names), bus_capacity):
            buses.append({
                "bus_name": f"Xe {len(buses) + 1}",
                "type": f"Xe {bus_capacity} chỗ",
                "occupants": all_names[i:i+bus_capacity],
                "capacity": bus_capacity
            })

        summary = f"Đã xếp {len(rooms)} phòng và {len(buses)} xe bus."
        if unspecified:
            summary += f" Lưu ý: {len(unspecified)} khách chưa khai giới tính, đã tạm xếp riêng — cần xác nhận trước khi chốt."

        return {
            "rooms": rooms,
            "buses": buses,
            "summary": summary,
            "_meta": {"llm_used": "MOCK", "reasoning": "Sử dụng dữ liệu MOCK để test."}
        }

    system_prompt = "Bạn là BondAI, trợ lý thông minh chuyên xếp phòng khách sạn và ghế xe bus cho các chuyến đi chơi công ty tại Việt Nam. Luôn trả về JSON hợp lệ."

    user_prompt = f"""
Danh sách người tham gia (kèm giới tính đã khai — "gender" có thể là "Nam", "Nữ", hoặc null nếu họ chưa khai):
{json.dumps(attendees, ensure_ascii=False)}

Nhiệm vụ:
1. Xếp họ vào các phòng khách sạn (Phòng 2 người hoặc 4 người). TUYỆT ĐỐI không xếp nam và nữ chung phòng dựa trên trường "gender". Với người có "gender" là null (chưa khai), xếp riêng thành các phòng khác, dán nhãn rõ "Chưa rõ giới tính — cần xác nhận" — KHÔNG được đoán giới tính từ tên và KHÔNG được bỏ sót họ khỏi danh sách phòng.
2. Xếp họ lên các chuyến xe bus (dùng "name" của mỗi người). Mỗi xe có SỨC CHỨA TỐI ĐA LÀ {bus_capacity} CHỖ. Hãy phân bổ hợp lý nhất.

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
            if _is_rate_limit_error(e):
                continue
            raise

    raise RuntimeError("Failed to generate smart allocation.")


async def modify_proposal_smart(current_proposal: dict, user_request: str) -> dict:
    """
    Sửa đổi một phần của proposal (timeline, budget, hoặc vendors) dựa trên yêu cầu chat của người dùng.
    """
    ds = get_dynamic_settings().get()
    
    if ds.use_mock_llm:
        await asyncio.sleep(1)
        return {
            "reply": "Đã ghi nhận yêu cầu: " + user_request + " (MOCK)",
            "updated_proposal": current_proposal
        }

    system_prompt = "Bạn là BondAI Copilot, trợ lý chỉnh sửa kế hoạch sự kiện thông minh. Nhiệm vụ của bạn là nhận kế hoạch JSON hiện tại và cập nhật nó dựa trên yêu cầu của người dùng. Luôn trả về định dạng JSON hợp lệ chứa `reply` (tin nhắn trả lời người dùng) và `updated_proposal` (bản JSON đầy đủ đã được chỉnh sửa)."
    
    user_prompt = f"""
Kế hoạch hiện tại:
{json.dumps(current_proposal, ensure_ascii=False)}

Yêu cầu sửa đổi từ người dùng:
"{user_request}"

Hãy áp dụng yêu cầu trên vào kế hoạch hiện tại (ví dụ: đổi nhà hàng, thêm thời gian giải lao, thêm nhà cung cấp, hoặc tính lại ngân sách).
TRẢ VỀ JSON DUY NHẤT có cấu trúc sau:
{{
  "reply": "Câu trả lời thân thiện cho người dùng, giải thích ngắn gọn bạn đã sửa những gì.",
  "updated_proposal": {{... kế hoạch JSON đã được cập nhật toàn bộ ...}}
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

            result = json.loads(raw)
            # Ensure budget alignment if needed
            if "updated_proposal" in result and "budget_breakdown" in result["updated_proposal"]:
                 budget = result["updated_proposal"]["budget_breakdown"].get("total", 0)
                 if budget > 0:
                     result["updated_proposal"] = align_proposal_budget(result["updated_proposal"], budget)
            return result
        except json.JSONDecodeError:
            continue
        except Exception as e:
            if _is_rate_limit_error(e):
                continue
            raise

    raise RuntimeError("Failed to process smart modification.")


async def summarize_votes(proposal: dict, vote_data: list) -> str:
    """Summarize votes using LLM"""
    from langchain_core.messages import HumanMessage, SystemMessage
    llm = _get_primary_llm()
    system_prompt = "Bạn là trợ lý AI phân tích kết quả bình chọn (vote) đi chơi của một nhóm. Hãy xem dữ liệu vote và Kế hoạch đi chơi, sau đó viết một đoạn text ngắn gọn (hỗ trợ markdown) tóm tắt: Ngày nào được chọn nhiều nhất? Địa điểm nào được quan tâm nhất? Mọi người có yêu cầu/bình luận gì đặc biệt không? Đừng quá máy móc, hãy viết thật tự nhiên."
    user_prompt = f"Kế hoạch:\n{proposal}\n\nDữ liệu Vote:\n{vote_data}"
    
    try:
        response = await llm.ainvoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
        return response.content
    except Exception as e:
        if _is_rate_limit_error(e):
            fallback_llm = _get_fallback_llm()
            response = await fallback_llm.ainvoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
            return response.content
        raise

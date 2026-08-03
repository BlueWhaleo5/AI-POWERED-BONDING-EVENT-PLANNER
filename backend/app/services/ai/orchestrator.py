"""
AI Proposal Orchestrator — Powered by Google Gemini Flash
Falls back to Groq (Llama 3) if Gemini quota is exceeded.
"""
import json
import re
import time
import asyncio
from collections import Counter
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from app.core.config import get_settings
from app.core.dynamic_settings import get_dynamic_settings
from app.schemas.schemas import InputMatrix

settings = get_settings()

# SYSTEM_PROMPT đã được chuyển sang dynamic_settings.json — đọc runtime qua get_dynamic_settings()

# The old design asked the LLM to invent the ENTIRE proposal in one shot —
# schedule structure, venue selection, and every cost number, all as free-form
# JSON. That put the plan's correctness (real venue names, right budget math,
# right number of days) entirely at the mercy of a single big LLM call, which
# is exactly what kept going wrong (vague venue names, wrong team_size/
# duration math, and burning through Gemini/Groq's free-tier quota fast on a
# large per-call token budget).
#
# Hybrid design instead: `_build_rule_based_proposal` deterministically builds
# the schedule/budget/venue selection straight from the DB `venues` list and
# plain formulas — zero LLM calls, zero rate-limit risk, real names
# guaranteed. `_NARRATIVE_PROMPT` is then used for exactly ONE small LLM call
# that only writes narrative text on top of that fixed skeleton (title,
# summary, why_recommended, per-activity description/tips, suggestions) —
# it cannot rename venues, change times, or touch any number. If that call
# fails or is rate-limited, the deterministic defaults are used as-is and a
# complete, correct proposal is still returned.
_NARRATIVE_PROMPT = """
Bạn sẽ nhận một KHUNG chương trình {event_type} đã được hệ thống dựng sẵn — lịch trình, địa điểm, và ngân sách đều đã CỐ ĐỊNH. Nhiệm vụ CHỈ là viết phần văn bản mô tả cho khung này. TUYỆT ĐỐI KHÔNG được đổi tên địa điểm, giờ giấc, hay bất kỳ con số nào.

**Thành phố:** {city}
**Số người:** {team_size} | **Số ngày:** {duration_days} | **Ngân sách:** {budget_total:,.0f} VNĐ
**Mục tiêu:** {objectives}
**Yêu cầu mềm:** {soft_requirements}

**Địa điểm lưu trú chính (đã chốt):** {hotel_name}

**Lịch trình đã chốt (ngày | giờ | hoạt động | địa điểm):**
{schedule_lines}

**Địa điểm khác có sẵn trong hệ thống, CHƯA dùng trong lịch trình trên (chỉ dùng để gợi ý thay thế):**
{leftover_lines}

Trả về DUY NHẤT JSON theo đúng schema sau (không thêm text nào khác):
{{
  "title": "Tiêu đề chương trình",
  "executive_summary": "Tóm tắt 2-3 câu",
  "hotel_why_recommended": "Lý do chọn {hotel_name} làm nơi lưu trú chính",
  "hotel_highlights": ["điểm nổi bật 1", "điểm nổi bật 2"],
  "timeline_notes": [
    {{"day": 1, "time": "08:00", "description": "Mô tả ngắn cho đúng mốc giờ/hoạt động này trong lịch trình đã chốt ở trên", "tips": ["mẹo 1"]}}
  ],
  "tips": ["mẹo chung cho cả chuyến 1", "mẹo chung 2"],
  "next_steps": ["bước tiếp theo 1", "bước tiếp theo 2"],
  "checklist_extra": [{{"timeframe": "một trong các mốc: '2 tuần trước sự kiện' / '1 tuần trước sự kiện' / '1-2 ngày trước sự kiện' / 'Trong ngày diễn ra' / 'Sau sự kiện' — CHỈ tạo mốc thời gian MỚI nếu việc đó thực sự không thuộc mốc nào ở trên", "tasks": ["..."]}}],
  "activity_suggestions": [
    {{"name": "PHẢI lấy nguyên tên từ danh sách Địa điểm khác ở trên — KHÔNG tự bịa, KHÔNG tự đổi tên, KHÔNG dùng mô tả mập mờ kiểu 'gần X'", "type": "Lưu trú/Ăn uống/Vui chơi", "description": "Lý do phù hợp làm lựa chọn thay thế", "estimated_cost": 0, "price_note": "...", "suitable_for": "..."}}
  ]
}}

LƯU Ý: "timeline_notes" phải khớp CHÍNH XÁC (day, time) với lịch trình đã chốt ở trên — không thêm mốc giờ mới, không đổi giờ có sẵn. "activity_suggestions" chỉ chọn tên trong danh sách "Địa điểm khác" — nếu danh sách đó trống hoặc không có lựa chọn phù hợp, để "activity_suggestions" là mảng rỗng thay vì bịa tên.
"""


def _is_rate_limit_error(e: Exception) -> bool:
    """Detect rate-limit/quota errors without matching unrelated substrings like 'generate' or 'duplicate'."""
    msg = str(e).lower()
    return "429" in msg or "quota" in msg or "rate limit" in msg or "rate_limit" in msg or "resourceexhausted" in msg


_VAGUE_VENUE_NAME_EXACT = [
    "nhà hàng địa phương", "địa điểm du lịch", "khu vui chơi",
    "khách sạn/trung tâm hội nghị", "nhà hàng xyz", "quán ăn abc",
    "resort nổi tiếng", "sảnh tiệc chính", "khu vực ngoài trời / bãi biển",
    "địa điểm tham quan", "khu resort", "nhà hàng resort", "quán ăn địa phương",
    "chợ địa phương", "khu du lịch sinh thái",
]
# "gần X" / "cạnh X" / "kế bên X" ("near/next to X") is a relative-location
# description, not a real venue name — the prompt (rule #6) tells the LLM
# never to use this pattern, but smaller/faster models don't reliably obey
# that instruction, so this is a hard code-level check on the actual output
# rather than trusting compliance.
_VAGUE_VENUE_NAME_RE = re.compile(r"\b(gần|cạnh|kế bên)\b", re.IGNORECASE)


def _is_vague_venue_name(name: str) -> bool:
    if not name or not name.strip():
        return False
    lower = name.strip().lower()
    # Exact match, not substring containment — confirmed against real DB
    # data that substring matching was a real bug: "Trường đua và khu vui
    # chơi V Cam Ranh" (a real, specific venue — "V Cam Ranh Racetrack &
    # Entertainment Complex") contains "khu vui chơi" as a substring and got
    # wrongly rejected, even though the full name is specific and real. The
    # same would misfire on well-known real venues like "Khu Vui Chơi Đầm
    # Sen" (an actual Saigon amusement park). The point of this list is to
    # catch an LLM outputting NOTHING but the bare generic phrase, not to
    # reject any real name that happens to contain one of these words.
    if lower in _VAGUE_VENUE_NAME_EXACT:
        return True
    return bool(_VAGUE_VENUE_NAME_RE.search(lower))


def _find_vague_venue_names(proposal: dict) -> list[str]:
    """Scan a proposal (from modify_proposal_smart's full-proposal LLM edits)
    for vague/generic venue names that slipped past the prompt instructions."""
    found = []
    for v in proposal.get("recommended_venues", []) or []:
        name = v.get("venue_name", "")
        if _is_vague_venue_name(name):
            found.append(name)
    for day in proposal.get("schedule", []) or []:
        for item in day.get("timeline", []) or []:
            name = item.get("venue_name", "")
            if _is_vague_venue_name(name):
                found.append(name)
            # Some models embed the vague location description in the
            # "activity" text itself (e.g. "Ăn trưa tại nhà hàng gần chợ
            # Nha Trang") instead of / in addition to venue_name — check
            # both, since either one reaching the user is the same problem.
            activity = item.get("activity", "")
            if _is_vague_venue_name(activity):
                found.append(activity)
    for a in proposal.get("activity_suggestions", []) or []:
        name = a.get("name", "")
        if _is_vague_venue_name(name):
            found.append(name)
    return found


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


def _normalize_checklist_timeframe(tf: str, known_timeframes: dict) -> str:
    """Fold an LLM-phrased timeframe into the matching baseline bucket instead
    of letting near-duplicates ("1 ngày trước khi khởi hành" vs. the
    baseline's "1-2 ngày trước sự kiện") slip through as separate sections.
    The prompt now lists the exact baseline strings, but smaller/faster
    models don't reliably copy them verbatim — this is the code-level check
    on the actual output, same rationale as `_is_vague_venue_name`. Without
    it, an unmatched timeframe gets appended as a brand-new section at the
    very END of the list (after "Sau sự kiện"), which reads as a pre-event
    task showing up after the post-event wrap-up."""
    if tf in known_timeframes:
        return tf
    lower = tf.strip().lower()
    if "sau" in lower and "trước" not in lower:
        return "Sau sự kiện"
    if any(kw in lower for kw in ["trong ngày", "diễn ra", "hôm nay", "ngày sự kiện", "ngày tổ chức"]):
        return "Trong ngày diễn ra"
    if "tuần" in lower:
        return "2 tuần trước sự kiện" if "2" in lower else "1 tuần trước sự kiện"
    if any(kw in lower for kw in ["trước", "khởi hành"]):
        return "1-2 ngày trước sự kiện"
    return tf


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
        tf = _normalize_checklist_timeframe(tf, known_timeframes)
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


def align_proposal_budget(proposal: dict, budget_total: float, input_matrix: dict | None = None) -> dict:
    """
    Ensure:
    1. The sum of items in the budget breakdown equals 'total'.
    2. The 'total' equals the requested budget_total.
    3. The sum of all timeline items' estimated_cost matches the 'catering' and 'activities' breakdown.

    `input_matrix` must be passed explicitly by the caller — it used to be
    read from `proposal.get("input_matrix", {})`, but nothing ever actually
    set that key on the proposal dict (it's a separate DB column, only ever
    merged in for the read-only public voting view), so team_size/duration_days
    silently defaulted to 1 here on every real generation regardless of the
    actual trip size, which threw off transport cost, catering floor, and
    accommodation nights.
    """
    input_matrix = input_matrix or {}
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
        is_hotel = v.get("is_accommodation") or v.get("ota_supported") or any(kw in v.get("why_recommended", "").lower() for kw in ["lưu trú", "luu tru", "nghỉ", "nghi", "khách sạn", "khach san", "hotel", "resort", "homestay"])
        if is_hotel:
            accommodation_name = v.get("venue_name", "")
            break
            
    team_size = max(int(input_matrix.get("team_size") or 1), 1)
    duration_days = max(int(input_matrix.get("duration_days") or 1), 1)
    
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

    # Defined here (moved above the cost-zeroing loop below) because that
    # loop needs is_catering: a meal that happens to be served at the hotel
    # (breakfast) is a real, separate catering cost, not another instance of
    # the room rate — it must NOT be zeroed out by the "hotel activities
    # other than check-in are free" rule below, which previously matched on
    # venue_name alone and silently erased the entire breakfast budget for
    # any schedule where breakfast's venue_name equals the hotel's name.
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
                elif is_catering(activity):
                    # A meal served at the hotel (e.g. breakfast) — leave its
                    # cost alone; it's tallied under "catering" below, not
                    # duplicated accommodation cost.
                    pass
                else:
                    # Other non-catering activities at the hotel (free time,
                    # etc.) should have 0 cost — already included in the room.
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
    event_type_key = str(input_matrix.get("event_type") or "default").lower()
    ref_prices = _CATERING_REF.get(event_type_key, _CATERING_REF["default"])
    breakfast_price, lunch_price, dinner_price = ref_prices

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

    def _absorb_drift(items: list, drift: int) -> None:
        """Add rounding drift to whichever item currently has the LARGEST
        cost, not just the last one in list order — e.g. the schedule's last
        day deliberately has no dinner (checkout day), so if that 0-cost item
        happened to be last in the list, dumping drift onto it would "revive"
        a dinner that was intentionally never scheduled (a few-thousand-VNĐ
        cost that reads as a data error, not a rounding artifact)."""
        if not items:
            return
        target = max(items, key=lambda i: i["estimated_cost"])
        target["estimated_cost"] = max(target["estimated_cost"] + drift, 0)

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
        # Fix rounding drift: largest catering item absorbs the remainder
        _absorb_drift(catering_items_raw, catering_floor - sum(i["estimated_cost"] for i in catering_items_raw))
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
        _absorb_drift(catering_items_raw, catering_ceiling - sum(i["estimated_cost"] for i in catering_items_raw))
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
            is_hotel = v.get("is_accommodation") or v.get("ota_supported") or any(kw in v.get("why_recommended", "").lower() for kw in ["lưu trú", "luu tru", "nghỉ", "nghi", "khách sạn", "khach san", "hotel", "resort", "homestay"])
            if is_hotel:
                timeline_venue_rental = int(v.get("estimated_cost") or 0)
                break
                
    bb["venue_rental"] = timeline_venue_rental * max(max(int(input_matrix.get("duration_days") or 1) - 1, 1), 1)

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
            ratio (not one factor shared across every category), then have
            the largest item absorb any rounding drift so the items still
            sum exactly to the category total (see _absorb_drift — using the
            largest item rather than blindly the last one in list order
            avoids both a negative cost and reviving a deliberately-zero
            item, e.g. the last day's dinner on a checkout day)."""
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
            _absorb_drift(items, new_total - sum(item["estimated_cost"] for item in items))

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


def _build_rule_based_proposal(input_matrix: InputMatrix, venues: list[dict]) -> dict:
    """
    Deterministically build a full proposal (schedule, budget, recommended
    venue, vendors) from the DB-sourced `venues` list and simple domain
    formulas — no LLM call, so no rate limits, no token cost, and no risk of
    vague/invented venue names. Narrative fields (title, summary,
    why_recommended, per-activity description/tips, activity_suggestions)
    get plain, honest default text here; `generate_proposal` layers one
    lightweight LLM call on top (`_NARRATIVE_PROMPT` / `_apply_narrative`) to
    make that text read naturally, falling back to these defaults if that
    call fails or is rate-limited.
    """
    budget_total = input_matrix.budget_total
    days = input_matrix.duration_days
    team_size = max(input_matrix.team_size, 1)
    event_type_key = (input_matrix.event_type or "teambuilding").lower()
    city = input_matrix.city

    # ── Realistic catering estimate based on actual meal count ──────────
    # Schedule: 1 breakfast + 1 lunch + 1 dinner per day.
    # Day 1 has no breakfast (travel day); last day has no dinner (check-out).
    _CATERING_REF = {
        "teambuilding": (80_000,  180_000,  280_000),
        "conference":   (60_000,  160_000,  250_000),
        "gala":         (0,        200_000,  450_000),
        "workshop":     (60_000,  150_000,  200_000),
        "training":     (60_000,  150_000,  200_000),
    }
    b_ref, l_ref, d_ref = _CATERING_REF.get(event_type_key, (80_000, 180_000, 280_000))

    breakfasts = max(days - 1, 0)   # Day 1 = travel, no breakfast
    lunches    = days
    dinners    = max(days - 1, 0)   # Last day check-out, no dinner
    if event_type_key == "gala":     # Gala = single-day dinner focus
        breakfasts, lunches, dinners = 0, max(days - 1, 0), days

    catering = max(
        int((breakfasts * b_ref + lunches * l_ref + dinners * d_ref) * team_size),
        int(budget_total * 0.15),   # Safety floor: at least 15% no matter what
    )

    def _transport_cost(size: int, d: int) -> int:
        if size <= 4:   base = 1_200_000
        elif size <= 16: base = size * 150_000 * 2
        elif size <= 29: base = 7_000_000
        elif size <= 45: base = 11_000_000
        else:            base = ((size // 45) + (1 if size % 45 else 0)) * 11_000_000
        return base + ((d - 1) * 400_000 if d > 1 and size > 16 else 0)

    transportation = _transport_cost(team_size, days)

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

    def _by_keywords(keywords: list[str]) -> list[str]:
        return [
            v["name"] for v in venues
            if any(kw in vt.lower() for vt in (v.get("venue_types") or []) for kw in keywords)
        ]

    hotel_names = _by_keywords(["hotel", "resort", "homestay"])
    # Full-meal dining only — used for the actual "Ăn trưa"/"Ăn tối" slots.
    # The real DB's category taxonomy (Google-Places-style slugs) always
    # suffixes cuisine-specific subtypes with "_restaurant" — e.g.
    # seafood_restaurant, family_restaurant, vietnamese_restaurant,
    # pho_restaurant, korean_restaurant — so matching "restaurant" alone
    # already covers all of those; no need to separately guess cuisine
    # words. Guessing broader words like bare "seafood" is actively wrong:
    # it also matches "seafood_wholesaler"/"seafood_market"/
    # "dried_seafood_store" tags, which are retail/wholesale seafood shops,
    # not restaurants — confirmed against the real Nha Trang data.
    restaurant_names = _by_keywords([
        "restaurant", "food_court", "eatery", "bistro", "buffet", "dining",
        "quan_an", "an_uong", "nha_hang",
    ])
    # Cafes/drinks: real "Ăn uống" venues, but not a fit for a scheduled
    # lunch/dinner slot — excluded from meal picks so a coffee shop or
    # bubble-tea stall doesn't end up as the group's dinner. Not used as a
    # schedule slot at all right now; they just fall through to
    # activity_suggestions. Keywords match the real DB tags directly
    # (coffee_shop, bubble_tea_store, ice_cream_shop, snack_bar, bakery).
    cafe_names = _by_keywords([
        "cafe", "coffee", "bakery", "tra_sua", "milk_tea", "bubble_tea",
        "ice_cream", "drink", "beverage", "snack_bar",
    ])
    # This USED to be "everything left over that isn't a hotel or
    # restaurant" — a catch-all that happily handed a 150-minute
    # "Teambuilding" slot to whatever was left in the venue list, including
    # things like a bubble tea stall whose category tag didn't match the
    # restaurant keywords above. Require an actual attraction/entertainment
    # keyword instead, so a mismatched leftover venue can't get slotted into
    # an activity it has nothing to do with. Includes temple/pagoda/church —
    # very common (and, per the real data, plentiful) sightseeing stops for
    # Vietnam group trips, not just theme-park-style "entertainment".
    # Excludes cafe_names defensively too — a venue tagged with both a cafe
    # keyword and an activity keyword (e.g. a "cafe_karaoke" combo tag)
    # should still not become the group's 150-minute Teambuilding stop.
    activity_names = [
        n for n in _by_keywords([
            "attraction", "entertainment", "amusement", "park", "beach",
            "tourist", "landmark", "museum", "zoo", "waterpark", "water_park",
            "cinema", "karaoke", "spa", "tour", "teambuilding", "outdoor",
            "adventure", "sightseeing", "recreation", "club",
            "temple", "pagoda", "church",
        ]) if n not in cafe_names
    ]

    def _honest_fallback(kind: str) -> str:
        # No matching venue in the DB search results at all — rather than
        # inventing a confident-sounding but fake generic name, or grabbing
        # an unrelated leftover venue just to fill the slot, say so plainly.
        # The cost shown alongside this is still a real market-rate budget
        # estimate for the category (independent of which specific venue
        # gets picked) — not tied to a venue that doesn't actually exist.
        return f"{kind} tại {city} — tổ chức cần tự chọn cụ thể (chưa có địa điểm phù hợp trong hệ thống)"

    def _pick(names: list[str], idx: int, kind: str) -> str:
        return names[idx % len(names)] if names else _honest_fallback(kind)

    # Every venue fetched from the DB already carries a Google Maps URL
    # (data_sources.google_maps_url — scraped alongside the venue, present
    # for effectively every row) or, failing that, enough info to build a
    # search link. There's no reason only the hotel gets a clickable link
    # while restaurants/activities in the schedule show as plain text.
    venue_by_name = {v["name"]: v for v in venues}

    def _venue_link(v: dict | None) -> str | None:
        if not v:
            return None
        maps_url = (v.get("data_sources") or {}).get("google_maps_url")
        if maps_url:
            return maps_url
        query = f"{v['name']} {city}".strip().replace(" ", "+")
        return f"https://www.google.com/search?q={query}"

    # NOTE: this must NOT fall back to venues[0] when hotel_names is empty —
    # venues[0] can (and in practice does, since the combined list is hotel
    # candidates first, then restaurant, then activity) be a restaurant or
    # attraction, which would then get presented as "the hotel" with a real
    # room-rate cost attached. If no real hotel-tagged venue exists, use the
    # honest fallback text instead of silently mislabeling an unrelated venue.
    hotel_venue = next((v for v in venues if v["name"] in hotel_names), None)
    hotel_name = hotel_venue["name"] if hotel_venue else _honest_fallback("Khách sạn/Resort")
    hotel_id = str(hotel_venue["id"]) if hotel_venue else None
    hotel_link = _venue_link(hotel_venue)

    schedule = []
    catering_so_far = 0
    activities_so_far = 0
    meal_idx = 0
    act_idx = 0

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

        lunch_name = _pick(restaurant_names, meal_idx, "Nhà hàng")
        meal_idx += 1
        dinner_name = _pick(restaurant_names, meal_idx, "Nhà hàng")
        meal_idx += 1
        activity_name = _pick(activity_names, act_idx, "Địa điểm hoạt động")
        act_idx += 1

        lunch_venue = venue_by_name.get(lunch_name)
        dinner_venue = venue_by_name.get(dinner_name)
        activity_venue = venue_by_name.get(activity_name)

        timeline = [
            {"time": "08:00", "activity": "Ăn sáng tại khách sạn/resort", "venue_name": hotel_name, "venue_id": hotel_id, "map_link": hotel_link, "duration_minutes": 60, "estimated_cost": b_cost, "description": "", "tips": []},
            {"time": "09:30", "activity": "Hoạt động Teambuilding tập thể", "venue_name": activity_name, "venue_id": str(activity_venue["id"]) if activity_venue else None, "map_link": _venue_link(activity_venue), "duration_minutes": 150, "estimated_cost": act_cost, "description": "", "tips": []},
            {"time": "12:00", "activity": "Ăn trưa & Nghỉ ngơi", "venue_name": lunch_name, "venue_id": str(lunch_venue["id"]) if lunch_venue else None, "map_link": _venue_link(lunch_venue), "duration_minutes": 90, "estimated_cost": l_cost, "description": "", "tips": []},
            {"time": "14:30", "activity": "Tham quan tự do & Nghỉ dưỡng", "venue_name": hotel_name, "venue_id": hotel_id, "map_link": hotel_link, "duration_minutes": 120, "estimated_cost": 0, "description": "", "tips": []},
            {"time": "18:00", "activity": "Tiệc tối Gala Dinner & Giao lưu", "venue_name": dinner_name, "venue_id": str(dinner_venue["id"]) if dinner_venue else None, "map_link": _venue_link(dinner_venue), "duration_minutes": 180, "estimated_cost": d_cost, "description": "", "tips": []},
        ]

        # Ground the transportation cost in an actual schedule line instead of
        # leaving it as a number that only exists in budget_breakdown/vendors
        # — align_proposal_budget already scans the timeline for a "di
        # chuyển"/"đón đoàn" activity to attach transport_cost to (see its
        # "Rule for Transportation" loop), but until now nothing ever put one
        # there, so that matching logic silently never fired and the cost
        # read as disconnected from the actual itinerary.
        if days == 1:
            timeline.insert(0, {"time": "06:30", "activity": "Di chuyển - Xe đưa đón đoàn khứ hồi trong ngày", "venue_name": "", "venue_id": None, "map_link": None, "duration_minutes": 60, "estimated_cost": 0, "description": "", "tips": []})
        elif d == 1:
            timeline.insert(0, {"time": "06:30", "activity": "Di chuyển - Đón đoàn khởi hành", "venue_name": "", "venue_id": None, "map_link": None, "duration_minutes": 90, "estimated_cost": 0, "description": "", "tips": []})
        elif d == days:
            timeline.append({"time": "20:30", "activity": "Di chuyển - Đưa đoàn về điểm xuất phát", "venue_name": "", "venue_id": None, "map_link": None, "duration_minutes": 90, "estimated_cost": 0, "description": "", "tips": []})

        schedule.append({
            "day": d,
            "timeline": timeline
        })

    def _venue_kind(v: dict) -> str:
        vt = [t.lower() for t in (v.get("venue_types") or [])]
        if any(kw in "".join(vt) for kw in ["hotel", "resort", "homestay"]):
            return "Lưu trú"
        if any(kw in "".join(vt) for kw in ["restaurant", "cafe", "food", "dining"]):
            return "Ăn uống"
        return "Vui chơi"

    scheduled_names = {hotel_name} | set(restaurant_names[:meal_idx]) | set(activity_names[:act_idx])
    activity_suggestions = [
        {
            "name": v["name"],
            "venue_id": str(v["id"]),
            "map_link": _venue_link(v),
            "type": _venue_kind(v),
            "description": f"Địa điểm khác tại {city} trong hệ thống, chưa được xếp vào lịch trình chính — có thể dùng thay thế.",
            "estimated_cost": int(v.get("price_per_person") or 0),
            "price_note": f"{v['price_per_person']:,.0f} VNĐ/người" if v.get("price_per_person") else "Báo giá",
            "suitable_for": event_type_key,
        }
        for v in venues if v["name"] not in scheduled_names
    ][:8]

    return {
        "title": f"Chương trình {input_matrix.event_type} tại {city}",
        "executive_summary": f"Kế hoạch {input_matrix.event_type} tại {city} cho {team_size} người trong {days} ngày, ngân sách {budget_total:,.0f} VNĐ.",
        "recommended_venues": [
            {
                "venue_id": str(hotel_venue["id"]) if hotel_venue else "00000000-0000-0000-0000-000000000000",
                "venue_name": hotel_name,
                "why_recommended": f"Địa điểm lưu trú chính tại {city}, phù hợp quy mô {team_size} người.",
                # Explicit marker so align_proposal_budget's accommodation
                # detection doesn't depend on "why_recommended" containing a
                # recognizable keyword — that text can be overwritten by the
                # narrative LLM pass (_apply_narrative) with wording that
                # doesn't happen to include any of the sniffed keywords,
                # which would silently break the hotel-cost-zeroing rule.
                "is_accommodation": True,
                "map_link": hotel_link,
                "estimated_cost": venue_rental,
                "price_note": "",
                "highlights": (hotel_venue.get("amenities") or [])[:3] if hotel_venue else [],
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
            {"type": "Xe đưa đón", "estimated_cost": transportation, "price_note": "Đã bao gồm trong ngân sách di chuyển", "notes": "Liên hệ nhà xe địa phương để xác nhận giá thực tế."}
        ],
        "activity_suggestions": activity_suggestions,
        "checklist": [],
        "next_steps": ["Duyệt kế hoạch", "Gửi link khảo sát ý kiến nhân viên"],
        "tips": ["Xác nhận số lượng người tham gia chính xác trước khi đặt cọc.", "Chuẩn bị phương án dự phòng thời tiết nếu có hoạt động ngoài trời."],
    }


def _build_narrative_prompt(input_matrix: InputMatrix, core: dict) -> str:
    schedule_lines = "\n".join(
        f"Ngày {day['day']} - {item['time']} | {item['activity']} | {item['venue_name']}"
        for day in core["schedule"] for item in day["timeline"]
    )
    leftover_lines = "\n".join(
        f"- {s['name']} ({s['type']})" for s in core["activity_suggestions"]
    ) or "Không có"
    hotel_name = core["recommended_venues"][0]["venue_name"] if core["recommended_venues"] else ""

    return _NARRATIVE_PROMPT.format(
        event_type=input_matrix.event_type,
        city=input_matrix.city,
        team_size=input_matrix.team_size,
        duration_days=input_matrix.duration_days,
        budget_total=input_matrix.budget_total,
        objectives=", ".join(input_matrix.objectives) or "team bonding chung",
        soft_requirements=input_matrix.soft_requirements or "Không có yêu cầu đặc biệt",
        hotel_name=hotel_name,
        schedule_lines=schedule_lines,
        leftover_lines=leftover_lines,
    )


def _apply_narrative(core: dict, narrative: dict) -> None:
    """Merge the lightweight LLM narrative pass onto the deterministic core
    IN PLACE. Only touches text fields — schedule structure, venue names,
    and every cost number stay exactly as the rule-based core computed them."""
    if narrative.get("title"):
        core["title"] = narrative["title"]
    if narrative.get("executive_summary"):
        core["executive_summary"] = narrative["executive_summary"]
    if core.get("recommended_venues"):
        if narrative.get("hotel_why_recommended"):
            core["recommended_venues"][0]["why_recommended"] = narrative["hotel_why_recommended"]
        if narrative.get("hotel_highlights"):
            core["recommended_venues"][0]["highlights"] = narrative["hotel_highlights"]

    notes_by_key = {}
    for note in narrative.get("timeline_notes") or []:
        day, time_ = note.get("day"), note.get("time")
        if day is not None and time_:
            notes_by_key[(int(day), time_)] = note
    for day in core.get("schedule", []):
        for item in day.get("timeline", []):
            note = notes_by_key.get((day["day"], item["time"]))
            if note:
                if note.get("description"):
                    item["description"] = note["description"]
                if note.get("tips"):
                    item["tips"] = note["tips"]

    if narrative.get("tips"):
        core["tips"] = narrative["tips"]
    if narrative.get("next_steps"):
        core["next_steps"] = narrative["next_steps"]
    if narrative.get("checklist_extra"):
        core["checklist"] = narrative["checklist_extra"]

    # activity_suggestions is the one field the LLM is allowed to shape
    # (choosing which leftover DB venues to feature and why) — still
    # defense-in-depth checked for vague names, and any entry naming a
    # venue outside the leftover list we gave it is dropped rather than
    # trusted, since that would mean it invented a name.
    known_names = {s["name"] for s in core.get("activity_suggestions") or []}
    suggestions = narrative.get("activity_suggestions") or []
    valid_suggestions = [
        s for s in suggestions
        if s.get("name") and s["name"] in known_names and not _is_vague_venue_name(s["name"])
    ]
    if valid_suggestions:
        core["activity_suggestions"] = valid_suggestions


async def generate_proposal(input_matrix: InputMatrix, venues: list[dict]) -> dict:
    """
    Hybrid pipeline: schedule, budget, and venue selection are built
    deterministically from the DB-sourced `venues` list and rule-based
    formulas (`_build_rule_based_proposal`) — no LLM involved, so no rate
    limits, no token cost, and real venue names are guaranteed. A single
    lightweight LLM call (Groq, falling back to Gemini) then only writes
    narrative text on top of that fixed skeleton; if that call fails or is
    rate-limited, the deterministic defaults are used as-is and a complete,
    correct proposal is still returned. Uses dynamic settings for model/temperature.
    """
    ds = get_dynamic_settings().get()
    core = _build_rule_based_proposal(input_matrix, venues)

    if ds.use_mock_llm:
        # Pure deterministic dev/test mode — skip the narrative LLM call too.
        await asyncio.sleep(1)  # Simulate latency for UI testing
        core["_meta"] = {"llm_used": "MOCK", "generation_time_seconds": 1.0}
        return align_proposal_budget(core, input_matrix.budget_total, input_matrix.model_dump())

    start = time.time()
    narrative_prompt = _build_narrative_prompt(input_matrix, core)
    messages = [
        SystemMessage(content=ds.system_prompt),
        HumanMessage(content=narrative_prompt),
    ]

    llm_used = "deterministic"
    # Try Groq first (fast, reliable free tier), then Gemini. Either failing
    # (rate limit, timeout, bad JSON) just means the deterministic defaults
    # from `core` are used as-is — never a hard failure.
    for llm_factory, name in [(_get_fallback_llm, "Groq"), (_get_primary_llm, "Gemini")]:
        try:
            llm = llm_factory()
            response = await asyncio.wait_for(llm.ainvoke(messages), timeout=15.0)
            raw = response.content.strip()

            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            narrative = json.loads(raw)
            _apply_narrative(core, narrative)
            llm_used = name
            break

        except (json.JSONDecodeError, asyncio.TimeoutError) as e:
            print(f"[WARNING] {name} narrative call timed out or returned invalid JSON ({type(e).__name__}), trying fallback...")
            continue
        except Exception as e:
            if _is_rate_limit_error(e):
                print(f"[WARNING] {name} narrative call rate limited, trying fallback...")
                continue
            print(f"[WARNING] {name} narrative call failed: {e}, trying fallback...")
            continue

    core["_meta"] = {
        "llm_used": llm_used,
        "generation_time_seconds": round(time.time() - start, 2),
    }
    return align_proposal_budget(core, input_matrix.budget_total, input_matrix.model_dump())


def _build_rule_based_allocation(attendees: list[dict], bus_capacity: int, llm_used: str) -> dict:
    """Deterministic room/bus allocation — used both for MOCK dev/test mode
    and as the real fallback when Gemini and Groq both fail (see
    `generate_smart_allocation`), so a token outage never leaves the
    organizer with nothing. Simple greedy pairing/chunking, not AI-optimized,
    but always correct: never mixes genders, never drops an attendee, never
    exceeds bus_capacity."""
    all_names = [a["name"] for a in attendees]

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
    if llm_used == "fallback":
        summary += " (AI đang quá tải nên hệ thống tự xếp theo quy tắc cơ bản — vui lòng kiểm tra lại trước khi chốt.)"

    return {
        "rooms": rooms,
        "buses": buses,
        "summary": summary,
        "_meta": {"llm_used": llm_used, "reasoning": "Sử dụng dữ liệu MOCK để test." if llm_used == "MOCK" else "AI không khả dụng, dùng phân bổ theo quy tắc."}
    }


async def generate_smart_allocation(attendees: list[dict], bus_capacity: int = 45) -> dict:
    """
    Use Gemini to intelligently group attendees into hotel rooms and buses.

    `attendees` is a list of {"name": str, "gender": str | None} — gender is
    "Nam", "Nữ", or None/missing (RSVP left it blank).
    """
    ds = get_dynamic_settings().get()
    if ds.use_mock_llm:
        await asyncio.sleep(1)
        return _build_rule_based_allocation(attendees, bus_capacity, "MOCK")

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

    # Both Gemini and Groq failed (rate limit/quota/timeout) or never
    # returned valid JSON — degrade to the deterministic allocator instead of
    # leaving the organizer with a hard error and no room/bus plan at all.
    return _build_rule_based_allocation(attendees, bus_capacity, "fallback")


async def modify_proposal_smart(current_proposal: dict, user_request: str, input_matrix: dict | None = None) -> dict:
    """
    Sửa đổi một phần của proposal (timeline, budget, hoặc vendors) dựa trên yêu cầu chat của người dùng.

    `input_matrix` (team_size/duration_days/event_type) is needed for
    `align_proposal_budget` to compute correct transport/catering/nights
    figures — see its docstring for why this must be passed explicitly.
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
Nếu cần thêm/đổi tên nhà hàng hay địa điểm, BẮT BUỘC dùng tên riêng thật đang hoạt động — TUYỆT ĐỐI không dùng mô tả chung chung ("nhà hàng địa phương") hay mô tả vị trí tương đối ("gần chợ X", "gần khu du lịch X").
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

            vague_names = _find_vague_venue_names(result.get("updated_proposal") or {})
            if vague_names:
                print(f"[WARNING] {name} produced vague/generic venue names {vague_names} in smart-modify, trying fallback...")
                continue

            # Ensure budget alignment if needed
            if "updated_proposal" in result and "budget_breakdown" in result["updated_proposal"]:
                 budget = result["updated_proposal"]["budget_breakdown"].get("total", 0)
                 if budget > 0:
                     result["updated_proposal"] = align_proposal_budget(result["updated_proposal"], budget, input_matrix)
            return result
        except json.JSONDecodeError:
            continue
        except Exception as e:
            if _is_rate_limit_error(e):
                continue
            raise

    # Both Gemini and Groq are rate-limited/quota-exhausted (or kept producing
    # invalid JSON / vague venue names) — tell the user plainly and hand back
    # the proposal untouched instead of a raw 500. Editing needs the LLM to
    # interpret free-form intent, so there's no rule-based equivalent to fall
    # back to here; the honest move is to say so, not silently drop the request.
    return {
        "reply": "Xin lỗi, hệ thống AI đang quá tải nên chưa thể xử lý yêu cầu chỉnh sửa này ngay bây giờ. Kế hoạch của bạn chưa bị thay đổi — vui lòng thử lại sau ít phút.",
        "updated_proposal": current_proposal,
    }


def _build_rule_based_vote_summary(proposal: dict, vote_data: list) -> str:
    """Plain statistical summary of vote_data — used when both Gemini and
    Groq are unavailable, so a token outage doesn't block the organizer from
    seeing which date/venue won. Not as fluent as the AI's prose, but every
    number in it is real, not guessed."""
    if not vote_data:
        return "Chưa có phản hồi bình chọn nào."

    venue_names = {
        str(v.get("venue_id")): v.get("venue_name")
        for v in (proposal.get("recommended_venues") or [])
        if v.get("venue_id")
    }

    date_counts = Counter(v["voted_date"] for v in vote_data if v.get("voted_date"))
    venue_counts = Counter(v["venue_id"] for v in vote_data if v.get("venue_id"))
    feedbacks = [v["feedback"].strip() for v in vote_data if (v.get("feedback") or "").strip()]

    lines = [f"**Tổng số phản hồi:** {len(vote_data)}"]

    if date_counts:
        top_date, top_date_n = date_counts.most_common(1)[0]
        lines.append(f"**Ngày được chọn nhiều nhất:** {top_date} ({top_date_n}/{len(vote_data)} phiếu)")

    if venue_counts:
        top_venue_id, top_venue_n = venue_counts.most_common(1)[0]
        venue_label = venue_names.get(str(top_venue_id), str(top_venue_id))
        lines.append(f"**Địa điểm được quan tâm nhất:** {venue_label} ({top_venue_n}/{len(vote_data)} phiếu)")

    if feedbacks:
        lines.append("**Ý kiến/yêu cầu đặc biệt:**")
        lines.extend(f"- {f}" for f in feedbacks[:10])
    else:
        lines.append("Không có ý kiến/yêu cầu đặc biệt nào được ghi nhận.")

    lines.append("\n*(Tóm tắt tự động theo số liệu — AI đang quá tải nên chưa thể viết văn phong tự nhiên.)*")
    return "\n".join(lines)


async def summarize_votes(proposal: dict, vote_data: list) -> str:
    """Summarize votes using LLM, falling back to a plain statistical
    summary (`_build_rule_based_vote_summary`) if both providers fail —
    this endpoint previously had no fallback at all and no MOCK-mode path,
    unlike every other LLM call in this module."""
    ds = get_dynamic_settings().get()
    if ds.use_mock_llm:
        await asyncio.sleep(1)
        return _build_rule_based_vote_summary(proposal, vote_data) + "\n\n*(MOCK mode)*"

    from langchain_core.messages import HumanMessage, SystemMessage
    system_prompt = "Bạn là trợ lý AI phân tích kết quả bình chọn (vote) đi chơi của một nhóm. Hãy xem dữ liệu vote và Kế hoạch đi chơi, sau đó viết một đoạn text ngắn gọn (hỗ trợ markdown) tóm tắt: Ngày nào được chọn nhiều nhất? Địa điểm nào được quan tâm nhất? Mọi người có yêu cầu/bình luận gì đặc biệt không? Đừng quá máy móc, hãy viết thật tự nhiên."
    user_prompt = f"Kế hoạch:\n{proposal}\n\nDữ liệu Vote:\n{vote_data}"

    for llm_factory in (_get_primary_llm, _get_fallback_llm):
        try:
            llm = llm_factory()
            response = await llm.ainvoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
            return response.content
        except Exception as e:
            if _is_rate_limit_error(e):
                continue
            raise

    return _build_rule_based_vote_summary(proposal, vote_data)

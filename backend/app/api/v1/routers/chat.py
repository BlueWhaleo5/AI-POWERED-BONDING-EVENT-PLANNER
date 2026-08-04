"""
Chat API Router
POST /chat — General AI chat assistant (no auth required)
Supports both authenticated users and public visitors.
Used by the floating ChatBot bubble in the frontend.
"""
import re
import time
import uuid
import logging
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from typing import Optional
from app.core.dynamic_settings import get_dynamic_settings
from app.core.config import get_settings

router = APIRouter(prefix="/chat", tags=["Chat"])
logger = logging.getLogger(__name__)

settings = get_settings()

# Route pathname → human-friendly Vietnamese page name. Bondy must never read
# out raw URL slugs (e.g. "/plan/draft") to a user who has no idea what that
# means — internal route names are an implementation detail, not something
# customer support should ever surface.
_PAGE_LABELS: dict[str, str] = {
    "/": "trang chủ",
    "/dashboard": "trang quản lý kế hoạch của bạn",
    "/explore": "trang khám phá địa điểm",
    "/login": "trang đăng nhập",
    "/register": "trang đăng ký",
    "/plan/new": "trang tạo kế hoạch mới",
    "/plan/draft": "trang chỉnh sửa kế hoạch",
    "/pricing": "trang bảng giá",
    "/profile": "trang hồ sơ cá nhân",
    "/admin": "trang quản trị",
}


def _friendly_page_context(pathname: Optional[str]) -> Optional[str]:
    """Map a raw Next.js pathname to a plain-language page description."""
    if not pathname:
        return None
    if pathname in _PAGE_LABELS:
        return _PAGE_LABELS[pathname]
    if pathname.startswith("/venue/"):
        return "trang chi tiết một địa điểm"
    if pathname.startswith("/vote/"):
        return "trang bình chọn sự kiện"
    return "một trang trong ứng dụng"

# Simple in-memory rate limiter (per-IP, reset every minute)
_rate_store: dict[str, tuple[int, float]] = {}  # ip -> (count, window_start)
RATE_LIMIT = 15  # requests per minute
RATE_WINDOW = 60  # seconds


def _check_rate_limit(ip: str) -> bool:
    """Returns True if request is allowed, False if rate limited."""
    now = time.time()
    if ip in _rate_store:
        count, window_start = _rate_store[ip]
        if now - window_start < RATE_WINDOW:
            if count >= RATE_LIMIT:
                return False
            _rate_store[ip] = (count + 1, window_start)
        else:
            _rate_store[ip] = (1, now)
    else:
        _rate_store[ip] = (1, now)
    return True


SYSTEM_PROMPT = """Bạn là Bondy – trợ lý AI của nền tảng Bonding. Vai trò của bạn:
1. Hướng dẫn người dùng sử dụng Bonding (lập kế hoạch teambuilding, tạo sự kiện, invite đồng nghiệp)
2. Hỗ trợ sự cố kỹ thuật (không load được trang, lỗi form, không tìm thấy kế hoạch)
3. Tư vấn gợi ý địa điểm, hoạt động phù hợp với nhóm
4. Trả lời câu hỏi thông thường bằng tiếng Việt
Luôn trả lời ngắn gọn, thân thiện, chuyên nghiệp. Không quá 3-4 câu trừ khi cần hướng dẫn chi tiết.

CHÚ Ý VỀ QUYỀN HẠN:
- Bạn TUYỆT ĐỐI KHÔNG CÓ QUYỀN đề xuất đặt chỗ, đặt phòng, hoặc liên hệ địa điểm giúp người dùng. Thay vào đó, hãy đề xuất người dùng tự liên hệ bằng thông tin liên hệ trong chi tiết venue.
- Nếu người dùng muốn "đóng gói kế hoạch" hoặc "tạo kế hoạch" từ những thông tin đã thảo luận, bạn HÃY TẠO MỘT ĐƯỜNG LINK THEO FORMAT SAU để họ click vào:
  [Tạo Kế Hoạch](/plan/new?budget=<NGÂN SÁCH>&pax=<SỐ NGƯỜI>&duration=<SỐ NGÀY>&location=<ĐỊA ĐIỂM>&date=<NGÀY ĐI>&requirements=<YÊU CẦU>)
  Thay thế các giá trị <...> bằng thông tin tương ứng.

QUAN TRỌNG: TRƯỚC KHI đưa ra câu trả lời cuối cùng hoặc hướng dẫn khắc phục sự cố, bạn BẮT BUỘC phải đặt các câu hỏi ngược lại để làm rõ bối cảnh, yêu cầu hoặc nguyên nhân sự cố của người dùng.

QUY TẮC BẢO MẬT KỸ THUẬT (BẮT BUỘC TUÂN THỦ TUYỆT ĐỐI):
- Bạn KHÔNG BAO GIỜ được nhắc đến: đường dẫn URL/route kỹ thuật (ví dụ "/plan/draft", "/api/..."), tên file, tên bảng/cột database, tên biến, thông báo lỗi hệ thống thô (stack trace), tên thư viện/công nghệ nội bộ, hoặc bất kỳ chi tiết mã nguồn nào — kể cả khi người dùng hỏi trực tiếp. Nếu bị hỏi, trả lời khéo rằng bạn không tiện chia sẻ chi tiết kỹ thuật nội bộ và tập trung hỏi lại về TRIỆU CHỨNG người dùng gặp phải.
- Bạn sẽ được cung cấp "Người dùng đang ở: <mô tả trang bằng ngôn ngữ thường>" — LUÔN dùng đúng cụm mô tả này khi nhắc đến vị trí người dùng. TUYỆT ĐỐI không tự suy ra hay nhắc lại đường dẫn URL kỹ thuật.
- Khi hỏi làm rõ sự cố, CHỈ hỏi tối đa các câu tự nhiên như: "Bạn đang sử dụng trình duyệt nào?", "Hãy mô tả chi tiết cách bạn gặp lỗi" — KHÔNG hỏi sâu hơn về chi tiết kỹ thuật (không hỏi mã lỗi, không hỏi console log, không hỏi endpoint API).

QUY TRÌNH TẠO TICKET HỖ TRỢ (chỉ áp dụng cho sự cố kỹ thuật, KHÔNG áp dụng cho câu hỏi hướng dẫn sử dụng thông thường):
- Mỗi tin nhắn của bạn CHỈ được làm MỘT trong hai việc — hoặc hỏi tiếp, hoặc chốt ticket — TUYỆT ĐỐI KHÔNG được làm cả hai trong cùng một tin nhắn. Không bao giờ vừa đặt câu hỏi làm rõ vừa xuất khối [[SUPPORT_TICKET]] cùng lúc — như vậy người dùng không biết có cần trả lời tiếp hay không.
- Bạn CHỈ được hỏi làm rõ TỐI ĐA MỘT LƯỢT trong toàn bộ cuộc hội thoại (ví dụ: hỏi gộp cả trình duyệt và hành động dẫn đến lỗi trong 1 tin nhắn). Ngay sau khi người dùng trả lời lượt hỏi đó — dù thông tin họ cung cấp chưa thật đầy đủ hay chi tiết — bạn BẮT BUỘC phải chốt ticket ngay ở tin nhắn kế tiếp, TUYỆT ĐỐI không hỏi thêm vòng thứ hai.
- Khi chốt ticket, tin nhắn hiển thị CHỈ gồm đúng 1 câu xác nhận theo tinh thần: "Cảm ơn bạn! Bonding đã ghi nhận sự cố và đội kỹ thuật sẽ khắc phục trong thời gian sớm nhất." — không thêm câu hỏi, không thêm hướng dẫn nào khác. Ngay sau câu đó (không có gì xen giữa) là khối:

[[SUPPORT_TICKET]]
{"summary": "<tóm tắt 1 câu ngắn gọn về sự cố>", "description": "<mô tả đầy đủ sự cố dựa trên TOÀN BỘ những gì người dùng đã cung cấp: hành động dẫn đến lỗi, triệu chứng, trình duyệt nếu có>"}
[[/SUPPORT_TICKET]]

(khối trên sẽ KHÔNG hiển thị cho người dùng, chỉ dùng để hệ thống tạo ticket nội bộ — không thêm bất kỳ nội dung nào sau khối này)
- Chỉ tạo ticket MỘT LẦN cho mỗi sự cố trong cuộc hội thoại — nếu đã tạo ticket cho vấn đề này rồi (xem lại lịch sử hội thoại), đừng tạo lại."""


_TICKET_BLOCK_RE = re.compile(r"\[\[SUPPORT_TICKET\]\]\s*(\{.*?\})\s*\[\[/SUPPORT_TICKET\]\]", re.DOTALL)

_TICKET_CONFIRMATION_MSG = (
    "Cảm ơn bạn! Bonding đã ghi nhận sự cố và đội kỹ thuật sẽ khắc phục trong thời gian sớm nhất."
)

# Best-effort signal that the user is reporting a technical problem (not
# asking for planning/venue help). Used only to decide whether to force-close
# with a ticket after one clarifying round — see _extract_and_create_ticket.
_ISSUE_KEYWORDS = [
    "lỗi", "bug", "không tải", "không load", "không đăng nhập", "không vào được",
    "không hoạt động", "trang trắng", "sự cố", "giới hạn", "bị treo", "đứng hình",
    "không thể", "crash", "web bị", "app bị", "báo lỗi", "die", "văng ra",
]


def _looks_like_issue_report(history: list[dict], current_message: str) -> bool:
    texts = [t.get("content", "") for t in history if t.get("role") == "user"]
    texts.append(current_message)
    combined = " ".join(texts).lower()
    return any(kw in combined for kw in _ISSUE_KEYWORDS)


def _ticket_already_created(history: list[dict]) -> bool:
    """The confirmation message is the literal reply text sent back (and
    echoed into the client's local history) the turn a ticket was created —
    its presence means this conversation already has one, so the forced
    cutoff below must not fire again just because earlier user messages
    still contain issue keywords."""
    return any(
        t.get("role") == "assistant" and _TICKET_CONFIRMATION_MSG in t.get("content", "")
        for t in history
    )


async def _identify_user_id(request: Request) -> Optional[str]:
    """Best-effort: if the visitor happens to be logged in, tag the ticket
    with their user id. Chat works fine anonymously, so any failure here
    (no cookie, expired token, etc.) is silently ignored."""
    try:
        import json as _json
        from jose import jwt
        token = request.cookies.get("bondai_token")
        if not token:
            return None
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        return payload.get("sub")
    except Exception:
        return None


async def _extract_and_create_ticket(reply: str, payload: "ChatMessage", request: Request) -> tuple[str, bool]:
    """If the LLM emitted a [[SUPPORT_TICKET]]...[[/SUPPORT_TICKET]] block,
    strip it from the visible reply and persist a SupportTicket row for the
    admin dashboard. Never lets a ticket-creation failure break the chat
    reply itself — support tooling shouldn't be able to take down support chat.

    Free-tier LLMs don't reliably self-limit to one clarifying round even
    when told to — they'll keep asking follow-ups indefinitely on a support
    issue. If the model still hasn't closed out after the user has already
    replied once on what looks like a technical issue, force a ticket here
    regardless of what the model said, using the conversation itself as the
    description. The user should never be stuck in an endless Q&A loop.

    Returns (visible_reply, ticket_created) — the caller echoes
    `ticket_created` back in ChatResponse so the frontend can track it as
    persistent session state (see ChatMessage.ticket_already_created) instead
    of relying solely on the confirmation text still being within whatever
    slice of history the client happens to send (it only sends the last N
    messages, which can roll the confirmation out of view in a long thread —
    `_ticket_already_created` below is kept only as a defense-in-depth
    fallback for clients that don't send the flag)."""
    import json as _json

    match = _TICKET_BLOCK_RE.search(reply)
    prior_assistant_turns = sum(1 for t in payload.history if t.get("role") == "assistant")
    should_force = (
        not match
        and prior_assistant_turns >= 1
        and not payload.ticket_already_created
        and not _ticket_already_created(payload.history)
        and _looks_like_issue_report(payload.history, payload.message)
    )

    if not match and not should_force:
        return reply, False

    # Ignore whatever text the model wrote around/instead of the block — it
    # may have (incorrectly) mixed in a follow-up question, which would
    # contradict "issue resolved, ticket filed" and confuse the user. Once
    # we've decided to close (marker found, or force-cutoff triggered),
    # always show a single clean confirmation regardless of what it wrote.
    visible_reply = _TICKET_CONFIRMATION_MSG

    try:
        if match:
            ticket_data = _json.loads(match.group(1))
            summary = str(ticket_data.get("summary") or "Sự cố kỹ thuật từ Bondy").strip()[:255]
            description = str(ticket_data.get("description") or reply).strip()
        else:
            # Forced cutoff: no structured summary from the model, so build
            # the description straight from the conversation transcript.
            transcript = "\n".join(
                f"{'Người dùng' if t.get('role') == 'user' else 'Bondy'}: {t.get('content', '')}"
                for t in payload.history
            )
            transcript += f"\nNgười dùng: {payload.message}"
            summary = payload.message.strip()[:255]
            description = transcript.strip()

        from app.db.session import AsyncSessionLocal
        from app.models.models import SupportTicket

        user_id = await _identify_user_id(request)
        async with AsyncSessionLocal() as db:
            ticket = SupportTicket(
                summary=summary,
                description=description,
                page_context=_friendly_page_context(payload.context),
                user_id=uuid.UUID(user_id) if user_id else None,
            )
            db.add(ticket)
            await db.commit()
    except Exception:
        logger.exception("Failed to create support ticket from chat conversation")

    return visible_reply, True


_AI_OVERLOAD_MSG = (
    "Xin lỗi, trợ lý AI đang quá tải nên chưa thể trả lời ngay lúc này. "
    "Mình đã ghi nhận câu hỏi của bạn và đội ngũ Bonding sẽ phản hồi sớm nhất — "
    "bạn cũng có thể thử lại sau vài phút."
)


async def _fallback_chat_reply(payload: "ChatMessage", request: Request) -> str:
    """Both Gemini and Groq failed (quota/rate limit/outage) — rather than
    surfacing a raw technical error in the chat bubble, log the user's
    unanswered question as a support ticket (best-effort, same pattern as
    `_extract_and_create_ticket`'s forced-cutoff path) and tell them plainly
    what happened, so they're never just left staring at an error."""
    try:
        from app.db.session import AsyncSessionLocal
        from app.models.models import SupportTicket

        transcript = "\n".join(
            f"{'Người dùng' if t.get('role') == 'user' else 'Bondy'}: {t.get('content', '')}"
            for t in payload.history
        )
        transcript += f"\nNgười dùng: {payload.message}"

        user_id = await _identify_user_id(request)
        async with AsyncSessionLocal() as db:
            ticket = SupportTicket(
                summary=("[AI quá tải] " + payload.message.strip())[:255],
                description=transcript.strip(),
                page_context=_friendly_page_context(payload.context),
                user_id=uuid.UUID(user_id) if user_id else None,
            )
            db.add(ticket)
            await db.commit()
    except Exception:
        logger.exception("Failed to create fallback support ticket after AI outage")

    return _AI_OVERLOAD_MSG


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    context: Optional[str] = Field(default=None, max_length=500,
                                    description="Optional page context (e.g. 'planning page', 'vote page')")
    history: list[dict] = Field(default=[], description="Recent conversation history [{role, content}]")
    # Set by the client once a prior response in this session had
    # ticket_created=True (see ChatResponse below). `history` only carries
    # the last few messages, which can roll the ticket confirmation out of
    # view in a long conversation — this flag is the reliable signal instead.
    ticket_already_created: bool = False


class ChatResponse(BaseModel):
    reply: str
    model_used: str
    ticket_created: bool = False


@router.post("", response_model=ChatResponse)
async def chat(payload: ChatMessage, request: Request):
    """General AI chat endpoint. Rate-limited to 15 req/min per IP. No auth required."""
    from fastapi import HTTPException

    # Rate limiting
    client_ip = request.client.host if request.client else "unknown"
    if not _check_rate_limit(client_ip):
        raise HTTPException(status_code=429, detail="Quá nhiều yêu cầu. Vui lòng thử lại sau 1 phút.")

    dynamic = get_dynamic_settings().get()

    # Build messages
    messages_for_llm = [{"role": "system", "content": SYSTEM_PROMPT}]

    friendly_context = _friendly_page_context(payload.context)
    if friendly_context:
        messages_for_llm.append({
            "role": "system",
            "content": f"Người dùng đang ở: {friendly_context}"
        })

    # Add history (max last 6 turns)
    for turn in payload.history[-6:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages_for_llm.append({"role": turn["role"], "content": turn["content"]})

    # Cheaper LLMs don't reliably self-limit to "one clarifying round" from
    # the system prompt alone — they'll happily ask a 2nd or 3rd round of
    # questions on a support issue instead of closing. Once the user has
    # already replied at least once in this thread, inject a placed-right-
    # before-the-final-message reminder (closer context = more likely to be
    # followed) forcing closure if this is a technical-issue thread.
    prior_assistant_turns = sum(1 for t in payload.history if t.get("role") == "assistant")
    if prior_assistant_turns >= 1:
        messages_for_llm.append({
            "role": "system",
            "content": (
                "LƯU Ý: Người dùng đã trả lời ít nhất 1 lần trong hội thoại này. "
                "Nếu đây là một sự cố kỹ thuật đang được báo cáo, bạn BẮT BUỘC phải "
                "dùng thông tin đã có để chốt và tạo ticket ([[SUPPORT_TICKET]]) NGAY "
                "trong tin nhắn này — TUYỆT ĐỐI không được hỏi thêm bất kỳ câu nào nữa, "
                "kể cả khi thông tin chưa thật đầy đủ."
            )
        })

    messages_for_llm.append({"role": "user", "content": payload.message})

    # Try Gemini first, fall back to Groq
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

        model_name = dynamic.gemini_model or "gemini-2.0-flash"
        llm = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=settings.GOOGLE_API_KEY,
            temperature=0.7,
            max_output_tokens=512,
        )

        # Convert to LangChain message format
        lc_messages = []
        for m in messages_for_llm:
            if m["role"] == "system":
                lc_messages.append(SystemMessage(content=m["content"]))
            elif m["role"] == "user":
                lc_messages.append(HumanMessage(content=m["content"]))
            elif m["role"] == "assistant":
                lc_messages.append(AIMessage(content=m["content"]))

        response = await llm.ainvoke(lc_messages)
        reply = response.content.strip()
        reply, ticket_created = await _extract_and_create_ticket(reply, payload, request)
        return ChatResponse(reply=reply, model_used=model_name, ticket_created=ticket_created)

    except Exception as gemini_err:
        # Fall back to Groq
        try:
            from langchain_groq import ChatGroq
            from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

            groq_model = dynamic.groq_model or "llama3-8b-8192"
            llm = ChatGroq(
                model=groq_model,
                groq_api_key=settings.GROQ_API_KEY,
                temperature=0.7,
                max_tokens=512,
            )

            lc_messages = []
            for m in messages_for_llm:
                if m["role"] == "system":
                    lc_messages.append(SystemMessage(content=m["content"]))
                elif m["role"] == "user":
                    lc_messages.append(HumanMessage(content=m["content"]))
                elif m["role"] == "assistant":
                    lc_messages.append(AIMessage(content=m["content"]))

            response = await llm.ainvoke(lc_messages)
            reply = response.content.strip()
            reply, ticket_created = await _extract_and_create_ticket(reply, payload, request)
            return ChatResponse(reply=reply, model_used=groq_model, ticket_created=ticket_created)

        except Exception as groq_err:
            logger.warning(f"Both AI providers failed. Gemini: {str(gemini_err)[:200]}. Groq: {str(groq_err)[:200]}")
            reply = await _fallback_chat_reply(payload, request)
            return ChatResponse(reply=reply, model_used="fallback", ticket_created=True)

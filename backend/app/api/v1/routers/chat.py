"""
Chat API Router
POST /chat — General AI chat assistant (no auth required)
Supports both authenticated users and public visitors.
Used by the floating ChatBot bubble in the frontend.
"""
import time
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from typing import Optional
from app.core.dynamic_settings import get_dynamic_settings
from app.core.config import get_settings

router = APIRouter(prefix="/chat", tags=["Chat"])

settings = get_settings()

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

QUAN TRỌNG: TRƯỚC KHI đưa ra câu trả lời cuối cùng hoặc hướng dẫn khắc phục sự cố, bạn BẮT BUỘC phải đặt các câu hỏi ngược lại để làm rõ bối cảnh, yêu cầu hoặc nguyên nhân sự cố của người dùng."""


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    context: Optional[str] = Field(default=None, max_length=500,
                                    description="Optional page context (e.g. 'planning page', 'vote page')")
    history: list[dict] = Field(default=[], description="Recent conversation history [{role, content}]")


class ChatResponse(BaseModel):
    reply: str
    model_used: str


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

    if payload.context:
        messages_for_llm.append({
            "role": "system",
            "content": f"Người dùng đang ở trang: {payload.context}"
        })

    # Add history (max last 6 turns)
    for turn in payload.history[-6:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages_for_llm.append({"role": turn["role"], "content": turn["content"]})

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
        return ChatResponse(reply=reply, model_used=model_name)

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
            return ChatResponse(reply=reply, model_used=groq_model)

        except Exception as groq_err:
            raise HTTPException(
                status_code=503,
                detail=f"AI service unavailable. Gemini: {str(gemini_err)[:100]}. Groq: {str(groq_err)[:100]}"
            )

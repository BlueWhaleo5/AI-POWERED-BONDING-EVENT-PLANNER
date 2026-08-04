"""
Dynamic Settings Manager — BondAI
Cho phép thay đổi cấu hình AI (model, temperature, prompt...) runtime
mà không cần restart server FastAPI.

File nguồn: backend/dynamic_settings.json
"""
import json
import asyncio
import logging
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Đường dẫn tới file JSON (relative với thư mục backend/)
# __file__ = backend/app/core/dynamic_settings.py → parents[2] = backend/
_SETTINGS_FILE = Path(__file__).parents[2] / "dynamic_settings.json"


class DynamicSettingsSchema(BaseModel):
    """Schema cho tất cả cấu hình động của hệ thống."""

    # LLM models
    gemini_model: str = Field(default="gemini-2.0-flash", description="Gemini model name")
    groq_model: str = Field(default="llama-3.3-70b-versatile", description="Groq fallback model name")

    # LLM behavior
    llm_temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Creativity level (0=deterministic, 2=very creative)")
    max_venues_per_proposal: int = Field(default=5, ge=1, le=20, description="Max venues passed to AI for proposal generation")
    use_mock_llm: bool = Field(default=False, description="Use mock LLM responses (for development/testing)")

    # AI Prompt
    system_prompt: str = Field(
        default=(
            "Bạn là BondAI, một chuyên gia lập kế hoạch teambuilding và sự kiện doanh nghiệp tại Việt Nam.\n"
            "Nhiệm vụ của bạn là tạo ra một proposal hoàn chỉnh, chuyên nghiệp và thực tế dựa trên thông tin đầu vào.\n\n"
            "Luôn trả lời bằng JSON hợp lệ theo đúng schema được yêu cầu. Không trả lời gì ngoài JSON."
        ),
        description="System prompt gửi tới LLM"
    )

    # Data enrichment
    enable_ai_enrichment: bool = Field(default=True, description="Enable AI-based venue data enrichment")
    google_places_max_enrich_per_run: int = Field(default=50, ge=0, le=500, description="Max Google Places API calls per scrape run")


class DynamicSettingsManager:
    """
    Singleton quản lý cấu hình động.
    - Load từ file JSON khi khởi động
    - Cho phép cập nhật runtime (ghi đè file)
    - Thread-safe nhờ asyncio.Lock
    """

    def __init__(self, settings_file: Path = _SETTINGS_FILE):
        self._file = settings_file
        self._settings: DynamicSettingsSchema = DynamicSettingsSchema()
        self._lock = asyncio.Lock()

    def load(self) -> None:
        """Load (hoặc reload) cấu hình từ file JSON. Gọi synchronously lúc startup."""
        if not self._file.exists():
            logger.warning(
                f"[DynamicSettings] File không tồn tại: {self._file}. "
                "Dùng giá trị mặc định và tạo file mới."
            )
            self._save_sync(self._settings.model_dump())
            return

        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
            self._settings = DynamicSettingsSchema(**raw)
            logger.info(f"[DynamicSettings] Loaded từ {self._file}")
        except Exception as e:
            logger.error(f"[DynamicSettings] Lỗi khi load file: {e}. Dùng giá trị mặc định.")

    def get(self) -> DynamicSettingsSchema:
        """Trả về snapshot cấu hình hiện tại."""
        return self._settings

    async def update(self, data: dict[str, Any]) -> DynamicSettingsSchema:
        """
        Cập nhật một hoặc nhiều trường cấu hình và ghi vào file JSON.
        Thread-safe: chỉ một coroutine được ghi cùng lúc.
        """
        async with self._lock:
            # Merge: giữ nguyên các field không được cập nhật
            current = self._settings.model_dump()
            current.update({k: v for k, v in data.items() if v is not None})
            self._settings = DynamicSettingsSchema(**current)
            await asyncio.to_thread(self._save_sync, current)
            logger.info(f"[DynamicSettings] Đã cập nhật: {list(data.keys())}")
            return self._settings

    async def reload(self) -> DynamicSettingsSchema:
        """Force reload từ file (dùng khi ai đó sửa file tay)."""
        async with self._lock:
            await asyncio.to_thread(self.load)
            return self._settings

    def _save_sync(self, data: dict) -> None:
        """Ghi file JSON (chạy trong thread pool để không block event loop)."""
        self._file.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )


# ── Singleton instance ──────────────────────────────────────────────────────
_manager = DynamicSettingsManager()


def get_dynamic_settings() -> DynamicSettingsManager:
    """FastAPI Depends hoặc gọi trực tiếp để lấy manager instance."""
    return _manager


def init_dynamic_settings() -> None:
    """Gọi một lần trong lifespan của FastAPI để load cấu hình từ file."""
    _manager.load()

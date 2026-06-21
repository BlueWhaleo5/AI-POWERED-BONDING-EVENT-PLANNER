"""
Admin Router — BondAI
Các endpoint quản trị, chỉ dành cho user có role=admin.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from app.core.security import get_current_user
from app.core.dynamic_settings import get_dynamic_settings, DynamicSettingsSchema
from app.models.models import User, UserRole
from app.schemas.schemas import DynamicSettingsUpdate

router = APIRouter(prefix="/admin", tags=["Admin"])


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency: chặn mọi request không phải admin."""
    if current_user.role != UserRole.admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập tính năng này. Chỉ Admin mới được phép.",
        )
    return current_user


@router.get(
    "/settings",
    response_model=DynamicSettingsSchema,
    summary="Đọc cấu hình động hiện tại",
    description="Trả về toàn bộ cấu hình AI và hệ thống đang được áp dụng. Chỉ Admin.",
)
async def get_settings(
    _: User = Depends(require_admin),
    manager=Depends(get_dynamic_settings),
):
    return manager.get()


@router.put(
    "/settings",
    response_model=DynamicSettingsSchema,
    summary="Cập nhật cấu hình động",
    description=(
        "Cập nhật một hoặc nhiều trường cấu hình. "
        "Chỉ cần gửi các field muốn thay đổi (partial update). "
        "Thay đổi có hiệu lực ngay lập tức, không cần restart server. Chỉ Admin."
    ),
)
async def update_settings(
    payload: DynamicSettingsUpdate,
    _: User = Depends(require_admin),
    manager=Depends(get_dynamic_settings),
):
    # Chỉ update các field được gửi lên (loại bỏ None)
    update_data = payload.model_dump(exclude_none=True)
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không có trường nào được cung cấp để cập nhật.",
        )
    return await manager.update(update_data)


@router.post(
    "/settings/reload",
    response_model=DynamicSettingsSchema,
    summary="Reload cấu hình từ file",
    description="Force reload dynamic_settings.json từ đĩa (dùng khi sửa file tay). Chỉ Admin.",
)
async def reload_settings(
    _: User = Depends(require_admin),
    manager=Depends(get_dynamic_settings),
):
    return await manager.reload()

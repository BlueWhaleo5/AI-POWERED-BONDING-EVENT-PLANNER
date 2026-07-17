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
    """Dependency: chặn mọi request không phải platform superadmin.

    NOTE: `current_user.role == UserRole.admin` means "owner of their own
    org" (can manage co-editors etc.) — it is NOT platform-wide access.
    Every self-signup becomes org-admin of their own new org, so gating
    this router on `role` would let any signup view/mutate data across
    ALL organizations. Platform access is a separate, manually-granted flag.
    """
    if not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập tính năng này. Chỉ Platform Admin mới được phép.",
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


# ──────────────────────────────────── Stats ────

@router.get("/stats", summary="Thống kê tổng quan hệ thống")
async def get_stats(
    _: User = Depends(require_admin),
):
    """Trả về số liệu tổng quan: users, proposals, venues, success rate."""
    from sqlalchemy import select, func
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel, Proposal, Venue, Organization

    async with AsyncSessionLocal() as db:
        total_users = (await db.execute(select(func.count()).select_from(UserModel))).scalar_one()
        total_proposals = (await db.execute(select(func.count()).select_from(Proposal))).scalar_one()
        done_proposals = (await db.execute(
            select(func.count()).where(Proposal.status == "done")
        )).scalar_one()
        failed_proposals = (await db.execute(
            select(func.count()).where(Proposal.status == "failed")
        )).scalar_one()
        total_venues = (await db.execute(select(func.count()).select_from(Venue))).scalar_one()
        total_orgs = (await db.execute(select(func.count()).select_from(Organization))).scalar_one()

    success_rate = round(done_proposals / total_proposals * 100, 1) if total_proposals else 0.0

    return {
        "total_users": total_users,
        "total_proposals": total_proposals,
        "done_proposals": done_proposals,
        "failed_proposals": failed_proposals,
        "success_rate": success_rate,
        "total_venues": total_venues,
        "total_organizations": total_orgs,
    }


# ──────────────────────────────────── Users ────

@router.get("/users", summary="Danh sách user (có phân trang)")
async def list_users(
    page: int = 1,
    page_size: int = 20,
    _: User = Depends(require_admin),
):
    """Trả về danh sách user với phân trang."""
    from sqlalchemy import select, func
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel, Organization

    async with AsyncSessionLocal() as db:
        offset = (page - 1) * page_size
        users_res = await db.execute(
            select(UserModel).order_by(UserModel.created_at.desc()).offset(offset).limit(page_size)
        )
        users = users_res.scalars().all()

        total = (await db.execute(select(func.count()).select_from(UserModel))).scalar_one()

        # Fetch org names
        org_ids = list({u.org_id for u in users})
        orgs_res = await db.execute(select(Organization).where(Organization.id.in_(org_ids)))
        org_map = {o.id: o.name for o in orgs_res.scalars().all()}

        items = [
            {
                "id": str(u.id),
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role.value,
                "org_id": str(u.org_id),
                "org_name": org_map.get(u.org_id, "—"),
                "export_count": u.export_count,
                "created_at": u.created_at.isoformat(),
            }
            for u in users
        ]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": -(-total // page_size),
    }


@router.put("/users/{user_id}/role", summary="Đổi role user")
async def update_user_role(
    user_id: str,
    payload: dict,
    _: User = Depends(require_admin),
):
    """Cập nhật role cho một user. Payload: {"role": "admin" | "hr" | "viewer"}"""
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel

    new_role = payload.get("role")
    if new_role not in [r.value for r in UserRole]:
        raise HTTPException(status_code=400, detail=f"Role không hợp lệ: {new_role}")

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(UserModel).where(UserModel.id == uuid.UUID(user_id))
        )
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User không tồn tại")

        user.role = UserRole(new_role)
        await db.commit()

    return {"id": user_id, "role": new_role, "message": "Cập nhật role thành công"}


# ──────────────────────────────────── Venues ────

@router.get("/venues", summary="Danh sách venue (có filter)")
async def list_venues(
    page: int = 1,
    page_size: int = 20,
    city: str | None = None,
    is_partner: bool | None = None,
    _: User = Depends(require_admin),
):
    """Danh sách venues với filter theo city và is_partner."""
    from sqlalchemy import select, func, and_
    from app.db.session import AsyncSessionLocal
    from app.models.models import Venue

    async with AsyncSessionLocal() as db:
        conditions = []
        if city:
            conditions.append(Venue.city == city)
        if is_partner is not None:
            conditions.append(Venue.is_partner == is_partner)

        base_q = select(Venue)
        if conditions:
            base_q = base_q.where(and_(*conditions))

        total = (await db.execute(
            select(func.count()).select_from(base_q.subquery())
        )).scalar_one()

        offset = (page - 1) * page_size
        venues_res = await db.execute(
            base_q.order_by(Venue.created_at.desc()).offset(offset).limit(page_size)
        )
        venues = venues_res.scalars().all()

        items = [
            {
                "id": str(v.id),
                "name": v.name,
                "city": v.city,
                "district": v.district,
                "address": v.address,
                "capacity_min": v.capacity_min,
                "capacity_max": v.capacity_max,
                "avg_rating": v.avg_rating,
                "is_partner": v.is_partner,
                "data_quality_score": v.data_quality_score,
                "created_at": v.created_at.isoformat(),
            }
            for v in venues
        ]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": -(-total // page_size),
    }


@router.delete("/venues/{venue_id}", summary="Xóa venue")
async def delete_venue(
    venue_id: str,
    _: User = Depends(require_admin),
):
    """Xóa venue khỏi PostgreSQL."""
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.models import Venue

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Venue).where(Venue.id == uuid.UUID(venue_id))
        )
        venue = result.scalar_one_or_none()
        if not venue:
            raise HTTPException(status_code=404, detail="Venue không tồn tại")

        await db.delete(venue)
        await db.commit()

    return {"message": "Venue đã được xóa thành công"}

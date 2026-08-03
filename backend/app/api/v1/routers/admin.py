"""
Admin Router — BondAI
Các endpoint quản trị, chỉ dành cho user có role=admin.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from app.core.security import get_current_user
from app.core.dynamic_settings import get_dynamic_settings, DynamicSettingsSchema
from app.models.models import User, UserRole, PlatformRole
from app.schemas.schemas import DynamicSettingsUpdate

router = APIRouter(prefix="/admin", tags=["Admin"])


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency: chặn mọi request không phải platform staff (Moderator/SMod/Admin).

    NOTE: `current_user.role == UserRole.admin` means "owner of their own
    org" (can manage co-editors etc.) — it is NOT platform-wide access.
    Every self-signup becomes org-admin of their own new org, so gating
    this router on `role` would let any signup view/mutate data across
    ALL organizations. Platform access is a separate, manually-granted tier
    (`platform_role`). Moderator/SMod get dashboard + read/support access;
    only `platform_role == admin` (see `require_full_admin` below) may take
    destructive actions like deleting venues or banning/deleting accounts.
    """
    if current_user.platform_role == PlatformRole.member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập tính năng này. Chỉ Platform Staff mới được phép.",
        )
    return current_user


def require_full_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency: chỉ tier `admin` cao nhất — xóa venue, chặn/xóa tài khoản, đổi platform_role."""
    if current_user.platform_role != PlatformRole.admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ Admin (tier cao nhất) mới được phép thực hiện thao tác này.",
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
    from app.models.models import User as UserModel, Proposal, Venue, Organization, SupportTicket, TicketStatus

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
        open_tickets = (await db.execute(
            select(func.count()).where(SupportTicket.status != TicketStatus.resolved)
        )).scalar_one()

    success_rate = round(done_proposals / total_proposals * 100, 1) if total_proposals else 0.0

    return {
        "total_users": total_users,
        "total_proposals": total_proposals,
        "done_proposals": done_proposals,
        "failed_proposals": failed_proposals,
        "success_rate": success_rate,
        "total_venues": total_venues,
        "total_organizations": total_orgs,
        "open_tickets": open_tickets,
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
                "platform_role": u.platform_role.value,
                "is_banned": u.is_banned,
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


@router.put("/users/{user_id}/platform-role", summary="Đổi platform_role (Moderator/SMod/Admin) — chỉ Admin")
async def update_platform_role(
    user_id: str,
    payload: dict,
    current: User = Depends(require_full_admin),
):
    """Cập nhật tier staff cho một user. Payload: {"platform_role": "member" | "moderator" | "smod" | "admin"}"""
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel

    new_role = payload.get("platform_role")
    if new_role not in [r.value for r in PlatformRole]:
        raise HTTPException(status_code=400, detail=f"platform_role không hợp lệ: {new_role}")

    target_id = uuid.UUID(user_id)
    if target_id == current.id and new_role != PlatformRole.admin.value:
        raise HTTPException(status_code=400, detail="Không thể tự hạ quyền admin của chính mình.")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(UserModel).where(UserModel.id == target_id))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User không tồn tại")

        user.platform_role = PlatformRole(new_role)
        user.is_platform_admin = user.platform_role != PlatformRole.member
        await db.commit()

    return {"id": user_id, "platform_role": new_role, "message": "Cập nhật platform_role thành công"}


@router.post("/users/{user_id}/ban", summary="Chặn tài khoản — chỉ Admin")
async def ban_user(
    user_id: str,
    current: User = Depends(require_full_admin),
):
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel

    target_id = uuid.UUID(user_id)
    if target_id == current.id:
        raise HTTPException(status_code=400, detail="Không thể tự chặn chính mình.")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(UserModel).where(UserModel.id == target_id))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User không tồn tại")

        user.is_banned = True
        await db.commit()

    return {"id": user_id, "is_banned": True, "message": "Đã chặn tài khoản"}


@router.post("/users/{user_id}/unban", summary="Bỏ chặn tài khoản — chỉ Admin")
async def unban_user(
    user_id: str,
    _: User = Depends(require_full_admin),
):
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(UserModel).where(UserModel.id == uuid.UUID(user_id)))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User không tồn tại")

        user.is_banned = False
        await db.commit()

    return {"id": user_id, "is_banned": False, "message": "Đã bỏ chặn tài khoản"}


@router.delete("/users/{user_id}", summary="Xóa tài khoản — chỉ Admin")
async def delete_user(
    user_id: str,
    current: User = Depends(require_full_admin),
):
    import uuid
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from app.db.session import AsyncSessionLocal
    from app.models.models import User as UserModel

    target_id = uuid.UUID(user_id)
    if target_id == current.id:
        raise HTTPException(status_code=400, detail="Không thể tự xóa chính mình.")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(UserModel).where(UserModel.id == target_id))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User không tồn tại")

        await db.delete(user)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Không thể xóa: tài khoản này còn kế hoạch/bình luận liên kết. Hãy chặn (ban) thay vì xóa, hoặc xóa các kế hoạch của họ trước.",
            )

    return {"id": user_id, "message": "Đã xóa tài khoản"}


# ──────────────────────────────────── Venues ────

@router.get("/venues", summary="Danh sách venue (có filter)")
async def list_venues(
    page: int = 1,
    page_size: int = 20,
    city: str | None = None,
    is_partner: bool | None = None,
    search: str | None = None,
    _: User = Depends(require_admin),
):
    """Danh sách venues với filter theo city, is_partner, và search (tên/thành phố/địa chỉ)."""
    from sqlalchemy import select, func, and_, or_
    from app.db.session import AsyncSessionLocal
    from app.models.models import Venue

    async with AsyncSessionLocal() as db:
        conditions = []
        if city:
            conditions.append(Venue.city == city)
        if is_partner is not None:
            conditions.append(Venue.is_partner == is_partner)
        if search:
            pattern = f"%{search.strip()}%"
            conditions.append(or_(
                Venue.name.ilike(pattern),
                Venue.city.ilike(pattern),
                Venue.address.ilike(pattern),
            ))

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


@router.delete("/venues/{venue_id}", summary="Xóa venue (chỉ Admin)")
async def delete_venue(
    venue_id: str,
    _: User = Depends(require_full_admin),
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


# ──────────────────────────────────── Support Tickets ────
# Created automatically by Bondy (chat.py) when a user reports a technical
# issue with enough detail. Any staff tier (moderator/smod/admin) can triage
# these — it's a support duty, not a destructive admin-only action.

@router.get("/tickets", summary="Danh sách ticket hỗ trợ (có phân trang, filter theo status)")
async def list_tickets(
    page: int = 1,
    page_size: int = 20,
    status_filter: str | None = None,
    _: User = Depends(require_admin),
):
    from sqlalchemy import select, func
    from app.db.session import AsyncSessionLocal
    from app.models.models import SupportTicket, TicketStatus, User as UserModel

    async with AsyncSessionLocal() as db:
        base_q = select(SupportTicket)
        if status_filter:
            if status_filter not in [s.value for s in TicketStatus]:
                raise HTTPException(status_code=400, detail=f"status không hợp lệ: {status_filter}")
            base_q = base_q.where(SupportTicket.status == TicketStatus(status_filter))

        total = (await db.execute(select(func.count()).select_from(base_q.subquery()))).scalar_one()

        offset = (page - 1) * page_size
        tickets_res = await db.execute(
            base_q.order_by(SupportTicket.created_at.desc()).offset(offset).limit(page_size)
        )
        tickets = tickets_res.scalars().all()

        user_ids = [t.user_id for t in tickets if t.user_id]
        user_map = {}
        if user_ids:
            users_res = await db.execute(select(UserModel).where(UserModel.id.in_(user_ids)))
            user_map = {u.id: u for u in users_res.scalars().all()}

        items = [
            {
                "id": str(t.id),
                "summary": t.summary,
                "description": t.description,
                "page_context": t.page_context,
                "status": t.status.value,
                "reporter_name": user_map[t.user_id].full_name if t.user_id in user_map else None,
                "reporter_email": user_map[t.user_id].email if t.user_id in user_map else t.reporter_email,
                "created_at": t.created_at.isoformat(),
            }
            for t in tickets
        ]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": -(-total // page_size),
    }


@router.put("/tickets/{ticket_id}/status", summary="Cập nhật trạng thái ticket")
async def update_ticket_status(
    ticket_id: str,
    payload: dict,
    _: User = Depends(require_admin),
):
    import uuid
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.models.models import SupportTicket, TicketStatus

    new_status = payload.get("status")
    if new_status not in [s.value for s in TicketStatus]:
        raise HTTPException(status_code=400, detail=f"status không hợp lệ: {new_status}")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(SupportTicket).where(SupportTicket.id == uuid.UUID(ticket_id)))
        ticket = result.scalar_one_or_none()
        if not ticket:
            raise HTTPException(status_code=404, detail="Ticket không tồn tại")

        ticket.status = TicketStatus(new_status)
        await db.commit()

    return {"id": ticket_id, "status": new_status, "message": "Cập nhật trạng thái ticket thành công"}

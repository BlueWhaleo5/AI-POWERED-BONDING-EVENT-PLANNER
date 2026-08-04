import secrets
from datetime import timedelta
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Response, status, Form
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.db.session import get_db
from app.models.models import User, Organization
from app.schemas.schemas import UserRegister, UserLogin, TokenResponse
from app.core.security import (
    hash_password, verify_password, create_access_token, get_current_user,
    ACCESS_TOKEN_EXPIRE_MINUTES,
)
from app.core.config import get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])

_COOKIE_NAME = "bondai_token"
_COOKIE_MAX_AGE = ACCESS_TOKEN_EXPIRE_MINUTES * 60  # seconds


def _set_auth_cookie(response: Response, token: str) -> None:
    """Ghi JWT vào HTTP-Only cookie."""
    is_production = get_settings().APP_ENV == "production"
    response.set_cookie(
        key=_COOKIE_NAME,
        value=token,
        httponly=True,             # Không thể đọc bằng JavaScript — ngăn XSS
        secure=is_production,      # True khi deploy HTTPS, False cho localhost dev (HTTP)
        samesite="lax",            # Ngăn CSRF trong khi vẫn hoạt động cross-site navigation
        max_age=_COOKIE_MAX_AGE,
        path="/",
    )


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(payload: UserRegister, response: Response, db: AsyncSession = Depends(get_db)):
    # Check duplicate email
    existing = await db.execute(select(User).where(User.email == payload.email))
    existing_user = existing.scalar_one_or_none()
    
    if existing_user:
        is_claimable_placeholder = (
            existing_user.role == "viewer"
            and existing_user.full_name == existing_user.email
            and existing_user.invite_token is not None
        )
        if is_claimable_placeholder and payload.invite_token and secrets.compare_digest(
            existing_user.invite_token, payload.invite_token
        ):
            # Upgrade temporary (co-editor invite) account to a full account.
            # Requires the exact token issued in the invitation email —
            # without it, anyone who learns the invited email could otherwise
            # register first and hijack the account and its proposal access.
            org = Organization(name=payload.org_name)
            db.add(org)
            await db.flush()

            existing_user.org_id = org.id
            existing_user.hashed_password = hash_password(payload.password)
            existing_user.full_name = payload.full_name
            existing_user.role = "admin"
            existing_user.invite_token = None  # single-use
            user = existing_user
        else:
            raise HTTPException(status_code=400, detail="Email already registered")
    else:
        # Create org + user atomically
        org = Organization(name=payload.org_name)
        db.add(org)
        await db.flush()

        user = User(
            org_id=org.id,
            email=payload.email,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
            role="admin",  # first user of org is admin
        )
        db.add(user)

    try:
        await db.commit()
    except IntegrityError:
        # Two concurrent /auth/register calls for the same email can both
        # pass the `existing_user is None` check above before either commits
        # — the second commit then hits the users.email unique constraint.
        # Surface the same friendly 400 instead of an unhandled 500.
        await db.rollback()
        raise HTTPException(status_code=400, detail="Email already registered")
    await db.refresh(user)

    token = create_access_token({"sub": str(user.id), "org_id": str(org.id), "role": user.role.value})
    _set_auth_cookie(response, token)
    return TokenResponse(
        access_token=token,
        user_id=str(user.id),
        org_id=str(org.id),
        role=user.role.value,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    response: Response,
    db: AsyncSession = Depends(get_db)
):
    try:
        result = await db.execute(select(User).where(User.email == username))
        user = result.scalar_one_or_none()
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable. Please retry in a moment."
        ) from e

    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Tài khoản này đã bị chặn.")

    token = create_access_token({"sub": str(user.id), "org_id": str(user.org_id), "role": user.role.value})
    _set_auth_cookie(response, token)
    return TokenResponse(
        access_token=token,
        user_id=str(user.id),
        org_id=str(user.org_id),
        role=user.role.value,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
    )


@router.post("/logout", status_code=200, summary="Đăng xuất — xóa auth cookie")
async def logout(response: Response):
    response.delete_cookie(key=_COOKIE_NAME, path="/", samesite="lax")
    return {"message": "Đăng xuất thành công"}


@router.get("/ws-token", summary="Short-lived token for authenticating the Socket.IO workspace connection")
async def get_ws_token(current_user: User = Depends(get_current_user)):
    """
    The Socket.IO handshake can't rely on the httpOnly auth cookie reaching
    the backend the same way a normal fetch() does (different origin/port in
    prod, no automatic credentialed handshake for websocket transport), so
    the client fetches a short-lived token here (over the already-authenticated
    REST session) and passes it explicitly via `auth: { token }` on connect.
    """
    token = create_access_token(
        {"sub": str(current_user.id)}, expires_delta=timedelta(minutes=5)
    )
    return {"ws_token": token}


@router.get("/me")
async def me(current_user: User = Depends(get_current_user)):
    return {
        "id": str(current_user.id),
        "email": current_user.email,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "org_id": str(current_user.org_id),
        "export_count": current_user.export_count,
        "avatar_url": current_user.avatar_url,
        "is_platform_admin": current_user.is_platform_admin,
        "platform_role": current_user.platform_role.value,
    }

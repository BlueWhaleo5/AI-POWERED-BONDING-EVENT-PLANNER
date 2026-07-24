"""
Database session management for BondAI.

Vấn đề: Supabase Postgres Pooler (Transaction Mode, port 5432) tự đóng
các kết nối rảnh sau ~5 phút. SQLAlchemy's pool_pre_ping=True KHÔNG hoạt
động với asyncpg vì asyncpg không hỗ trợ ping synchronous.

Giải pháp: dùng event listener 'checkout' để bắt
InterfaceError / connection-closed và tự invalidate kết nối hỏng,
buộc pool tạo kết nối mới cho request tiếp theo.
"""
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from app.core.config import get_settings
import asyncpg

settings = get_settings()

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,           # Tắt echo để không spam log trong dev
    pool_size=5,          # Supabase free tier giới hạn 15 conn — giữ pool nhỏ
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=120,     # Tái tạo conn sau 2 phút — an toàn hơn timeout 5' của Supabase
    pool_timeout=30,
    connect_args={
        "command_timeout": 30,
        "server_settings": {
            "jit": "off",
            "application_name": "bondai_backend",
        },
    },
)


@event.listens_for(engine.sync_engine, "connect")
def on_connect(dbapi_conn, connection_record):
    """Đánh dấu kết nối mới vừa được tạo."""
    connection_record.info["fresh"] = True


@event.listens_for(engine.sync_engine, "checkout")
def on_checkout(dbapi_conn, connection_record, connection_proxy):
    """
    Được gọi mỗi khi pool 'checkout' một connection để dùng.
    Nếu connection đã bị server đóng, invalidate ngay để pool
    tạo connection mới thay vì trả về connection hỏng.
    """
    if connection_record.info.get("fresh"):
        connection_record.info["fresh"] = False
        return  # Connection mới toanh, không cần check

    # Kiểm tra connection còn sống không bằng cách gọi hàm nội bộ asyncpg
    try:
        # dbapi_conn ở đây là AsyncAdapt_asyncpg_connection
        # _connection là asyncpg.Connection thật
        raw: asyncpg.Connection = dbapi_conn._connection
        if raw is None or raw.is_closed():
            connection_record.invalidate()
    except Exception:
        connection_record.invalidate()


AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    """
    FastAPI dependency: cung cấp AsyncSession cho mỗi request.
    Tự commit hoặc rollback khi kết thúc, đóng session sau mỗi request.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

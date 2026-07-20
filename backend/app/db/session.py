from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.APP_ENV == "development",
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,  # Kiểm tra kết nối còn sống trước khi dùng — tránh lỗi
                         # "connection is closed" khi Postgres/pooler tự đóng
                         # kết nối rảnh (ví dụ Supabase pooler timeout).
    pool_recycle=1800,   # Chủ động tái tạo kết nối sau 30 phút, trước khi
                         # phía server (pooler) có thể đã đóng nó.
)

AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

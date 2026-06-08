"""
Alembic migration environment for BondAI.

Reuses the app's own settings/models so .env stays the single source of truth
for DATABASE_URL across runtime and migrations — no separate alembic DB config
to keep in sync.
"""
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

from app.core.config import get_settings
from app.db.session import Base
from app.models import models  # noqa: F401 — registers all tables on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

settings = get_settings()
# Alembic runs migrations synchronously; swap the async driver for the sync
# psycopg2 one. Runtime (app/db/session.py) keeps using asyncpg as-is.
sync_database_url = settings.DATABASE_URL.replace(
    "postgresql+asyncpg://", "postgresql+psycopg2://"
)
# `set_main_option` writes through configparser, which treats `%` as the start
# of an interpolation token — DB passwords are URL-encoded (e.g. `%40` for
# `@`) and contain literal `%`, so escape it as `%%` to keep it intact.
config.set_main_option("sqlalchemy.url", sync_database_url.replace("%", "%%"))


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

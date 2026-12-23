"""Alembic environment. The database URL comes from the app's own settings."""

from alembic import context
from sqlalchemy import NullPool, create_engine

from app.core.config import get_settings
from app.models import Base


def run() -> None:
    engine = create_engine(get_settings().database_url, poolclass=NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run()

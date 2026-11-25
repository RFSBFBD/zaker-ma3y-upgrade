from alembic import context
from app.core.config import get_settings
from app.core.db import Base
import app.models  # noqa: F401

from sqlalchemy import create_engine

target_metadata = Base.metadata


def run() -> None:
    engine = create_engine(get_settings().database_url, future=True)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()

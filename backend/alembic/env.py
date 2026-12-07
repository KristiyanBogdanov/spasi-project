"""Alembic environment: forward-only migrations run with the owner role."""

from sqlalchemy import create_engine

from alembic import context
from sportatlas_app.config import load_settings


def run_migrations_online() -> None:
    url = context.config.get_main_option("sqlalchemy.url") or load_settings().owner_url
    engine = create_engine(url, future=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None, version_table_schema="public")
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()

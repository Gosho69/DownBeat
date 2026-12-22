"""Alembic runs this file for every migration command. It uses the app's own connection."""

from logging.config import fileConfig

from alembic import context

from downbeat.db.models import Base
from downbeat.db.session import engine

fileConfig(context.config.config_file_name, disable_existing_loggers=False)

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()

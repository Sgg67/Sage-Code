# add necessary dependencies
import os
import sys
from logging.config import fileConfig
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, make_url
from sqlalchemy import pool
from sqlalchemy.exc import SQLAlchemyError
from alembic import context

# backend/ uses bare imports (`from database.database import ...`, `from
# models.models import ...` -- see main_endpoints.py/routers/auth.py), so it
# must be on sys.path the same way uvicorn's app_dir does it for the app itself.
BACKEND_DIR = Path(__file__).parents[1] / "src" / "codeagent" / "backend"
sys.path.insert(0, str(BACKEND_DIR))

# .env lives at the codeagent/ project root (parent of this alembic/ dir).
load_dotenv(Path(__file__).parents[1] / ".env")

from database.database import Base  # noqa: E402
from models.models import Users, Sessions, Messages  # noqa: E402,F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Overrides the placeholder in alembic.ini with the real connection string --
# keeps the Neon credential out of a file that isn't gitignored.
config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Users/Sessions/Messages share one Base (see database/database.py), so
# importing them above registers all three tables on this one metadata object.
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


# runs the migrations of the db offline and alters the database tables
def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    # get the url of the database
    url = config.get_main_option("sqlalchemy.url")
    # configure the db
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    # start the transaction of migrating the database
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    # Connection failures here can otherwise surface SQLAlchemy errors that
    # embed the raw DSN (including the plaintext password) in their message
    # -- re-raise with the password stripped so it never reaches the terminal.
    try:
        connectable = engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )

        with connectable.connect() as connection:
            context.configure(
                connection=connection, target_metadata=target_metadata
            )

            with context.begin_transaction():
                context.run_migrations()
    except SQLAlchemyError:
        safe_url = make_url(config.get_main_option("sqlalchemy.url")).render_as_string(
            hide_password=True
        )
        raise SQLAlchemyError(f"Migration failed connecting to {safe_url}") from None


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

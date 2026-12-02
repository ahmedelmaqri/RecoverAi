import sys
from pathlib import Path
from logging.config import fileConfig

from sqlalchemy import pool
from alembic import context

# Assurer que le chemin du backend est disponible pour l'import des modules
_app_root = Path(__file__).resolve().parents[1]
if str(_app_root) not in sys.path:
    sys.path.insert(0, str(_app_root))

from app.core.config import get_settings
from app.database import engine
from app.database.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Liaison des métadonnées pour permettre l'autogénération des migrations
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Exécute les migrations en mode 'offline'."""
    url = get_settings().database_url
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Exécute les migrations en mode 'online'."""
    connectable = engine

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

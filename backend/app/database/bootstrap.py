"""Initialisation de la base au démarrage : migrations Alembic, seeds et admin initial.

Usage (dans le conteneur backend, avant le lancement d'uvicorn) :
    python -m app.database.bootstrap

Toutes les étapes sont idempotentes : la commande peut être relancée sans effet de bord.
"""
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.logging import setup_logging
from app.database.seeds import init_db_seeds
from app.database.session import SessionLocal
from app.modules.auth.service import create_initial_admin

BACKEND_ROOT = Path(__file__).resolve().parents[2]

logger = logging.getLogger("recoverai.bootstrap")


def run_migrations() -> None:
    """Applique toutes les migrations Alembic jusqu'à la révision head."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.upgrade(config, "head")


def bootstrap() -> None:
    run_migrations()
    # La configuration de logging d'Alembic remplace la nôtre : on la restaure.
    setup_logging()

    with SessionLocal() as session:
        init_db_seeds(session)
        logger.info("Seeds appliqués (rôles et environnements).")

        admin = create_initial_admin(session)
        if admin is None:
            logger.info("Aucun administrateur initial configuré (INITIAL_ADMIN_* vides).")


if __name__ == "__main__":
    bootstrap()

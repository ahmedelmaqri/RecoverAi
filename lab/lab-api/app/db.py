"""Accès à lab-db avec un pool borné partagé entre les requêtes FastAPI."""
import os
from contextlib import contextmanager
from threading import Lock
from typing import Iterator

import psycopg2
from sqlalchemy import Connection, create_engine
from sqlalchemy.exc import SQLAlchemyError

CONNECT_TIMEOUT_SECONDS = 2


class DatabaseUnavailable(RuntimeError):
    """lab-db est injoignable ou a renvoyé une erreur."""


class Database:
    def __init__(self, dsn: str):
        # Le pool reste vide au démarrage. Après un arrêt de lab-db, vérifier
        # chaque connexion réutilisée avant la transaction, sans rejouer un INSERT.
        self._engine = create_engine(
            "postgresql+psycopg2://",
            creator=lambda: psycopg2.connect(dsn, connect_timeout=CONNECT_TIMEOUT_SECONDS),
            pool_size=5,
            max_overflow=3,
            pool_timeout=CONNECT_TIMEOUT_SECONDS,
            pool_pre_ping=True,
        )
        self._schema_lock = Lock()
        self._schema_ready = False

    def close(self) -> None:
        self._engine.dispose()

    @contextmanager
    def _connect(self) -> Iterator[Connection]:
        try:
            if not self._schema_ready:
                with self._schema_lock:
                    if not self._schema_ready:
                        with self._engine.begin() as conn:
                            conn.exec_driver_sql(
                                "CREATE TABLE IF NOT EXISTS items ("
                                " id SERIAL PRIMARY KEY,"
                                " name VARCHAR(100) NOT NULL,"
                                " created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                            )
                        self._schema_ready = True
            with self._engine.begin() as conn:
                yield conn
        except (SQLAlchemyError, psycopg2.Error) as exc:
            raise DatabaseUnavailable(str(exc).strip()) from exc

    def ping(self) -> None:
        with self._connect() as conn:
            conn.exec_driver_sql("SELECT 1")

    def list_items(self, limit: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.exec_driver_sql("SELECT id, name FROM items ORDER BY id DESC LIMIT %s", (limit,))
            return [dict(row) for row in rows.mappings()]

    def add_item(self, name: str) -> dict:
        with self._connect() as conn:
            rows = conn.exec_driver_sql("INSERT INTO items (name) VALUES (%s) RETURNING id", (name,))
            return {"id": rows.scalar_one(), "name": name}


def database_from_env() -> Database:
    return Database(
        os.environ.get(
            "LAB_DATABASE_URL",
            "postgresql://lab:lab_local_pwd@lab-db:5432/lab",
        )
    )

"""Accès à lab-db (PostgreSQL), volontairement simple : une connexion par requête."""
import os
from contextlib import contextmanager
from typing import Iterator

import psycopg2

CONNECT_TIMEOUT_SECONDS = 2


class DatabaseUnavailable(RuntimeError):
    """lab-db est injoignable ou a renvoyé une erreur."""


class Database:
    def __init__(self, dsn: str):
        self._dsn = dsn
        self._schema_ready = False

    @contextmanager
    def _connect(self) -> Iterator["psycopg2.extensions.connection"]:
        try:
            connection = psycopg2.connect(self._dsn, connect_timeout=CONNECT_TIMEOUT_SECONDS)
        except psycopg2.Error as exc:
            raise DatabaseUnavailable(str(exc).strip()) from exc
        try:
            with connection:
                with connection.cursor() as cursor:
                    if not self._schema_ready:
                        cursor.execute(
                            "CREATE TABLE IF NOT EXISTS items ("
                            " id SERIAL PRIMARY KEY,"
                            " name VARCHAR(100) NOT NULL,"
                            " created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                        )
                        self._schema_ready = True
                yield connection
        except psycopg2.Error as exc:
            raise DatabaseUnavailable(str(exc).strip()) from exc
        finally:
            connection.close()

    def ping(self) -> None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")

    def list_items(self, limit: int) -> list[dict]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT id, name FROM items ORDER BY id DESC LIMIT %s", (limit,))
            return [{"id": row[0], "name": row[1]} for row in cursor.fetchall()]

    def add_item(self, name: str) -> dict:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO items (name) VALUES (%s) RETURNING id", (name,))
            return {"id": cursor.fetchone()[0], "name": name}


def database_from_env() -> Database:
    return Database(
        os.environ.get(
            "LAB_DATABASE_URL",
            "postgresql://lab:lab_local_pwd@lab-db:5432/lab",
        )
    )

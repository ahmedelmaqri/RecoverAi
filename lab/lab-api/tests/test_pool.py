"""Tests du cycle de vie du pool sans serveur PostgreSQL."""
from unittest.mock import Mock

import psycopg2
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import QueuePool

from app import db


def test_reuse_and_reconnect_after_disconnect(monkeypatch):
    engine = create_engine("sqlite://", poolclass=QueuePool, pool_pre_ping=True)
    opened = []
    event.listen(engine, "connect", lambda conn, record: opened.append(conn))
    monkeypatch.setattr(db, "create_engine", lambda *args, **kwargs: engine)
    database = db.Database("unused")
    # SQLite sert uniquement à tester le pool, sans le DDL PostgreSQL.
    database._schema_ready = True
    database.ping()
    database.ping()
    assert len(opened) == 1
    assert engine.pool.checkedout() == 0
    opened[0].close()
    database.ping()
    assert len(opened) == 2
    database.close()
    assert engine.pool.checkedin() == 0


def test_database_down_then_retry(monkeypatch):
    connect = Mock(side_effect=psycopg2.OperationalError("connection refused"))
    monkeypatch.setattr(db.psycopg2, "connect", connect)
    database = db.Database("unused")
    assert not connect.called
    for _ in range(2):
        with pytest.raises(db.DatabaseUnavailable):
            database.ping()
        assert database._engine.pool.checkedout() == 0
    assert connect.call_count == 2
    database.close()

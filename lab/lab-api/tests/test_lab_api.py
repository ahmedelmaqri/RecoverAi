"""Tests de lab-api sans base réelle (lab-db simulée)."""
import random
import time

import pytest
from fastapi.testclient import TestClient

from app.db import DatabaseUnavailable
from app.faults import FaultManager
from app.main import app, get_database, get_fault_manager, get_fault_token

TOKEN = "test-lab-token"
HEADERS = {"X-Lab-Token": TOKEN}


class FakeDatabase:
    def __init__(self):
        self.items: list[dict] = []
        self.down = False

    def _check(self):
        if self.down:
            raise DatabaseUnavailable("connection refused")

    def ping(self):
        self._check()

    def list_items(self, limit):
        self._check()
        return self.items[-limit:]

    def add_item(self, name):
        self._check()
        item = {"id": len(self.items) + 1, "name": name}
        self.items.append(item)
        return item


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def db():
    return FakeDatabase()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def faults(clock):
    manager = FaultManager(clock=clock, rng=random.Random(0))
    yield manager
    manager.reset()


@pytest.fixture
def client(db, faults):
    app.dependency_overrides[get_database] = lambda: db
    app.dependency_overrides[get_fault_manager] = lambda: faults
    app.dependency_overrides[get_fault_token] = lambda: TOKEN
    yield TestClient(app)
    app.dependency_overrides.clear()


# --- trafic normal et dépendance -------------------------------------------------

def test_items_roundtrip(client):
    assert client.post("/items", json={"name": "a"}).status_code == 201
    response = client.get("/items")
    assert response.status_code == 200
    assert response.json() == [{"id": 1, "name": "a"}]


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["dependencies"] == {"lab-db": "up"}


def test_database_down_is_visible(client, db, caplog):
    db.down = True
    health = client.get("/health")
    assert health.status_code == 503
    assert health.json()["detail"]["dependencies"] == {"lab-db": "down"}
    assert client.get("/items").status_code == 503
    assert "connection refused" in caplog.text


# --- protection des pannes --------------------------------------------------------

def test_fault_endpoints_require_token(client):
    assert client.get("/faults").status_code == 401
    assert client.post("/faults/cpu", json={"duration_seconds": 1}, headers={"X-Lab-Token": "bad"}).status_code == 401


def test_faults_disabled_without_configured_token(client):
    app.dependency_overrides[get_fault_token] = lambda: ""
    assert client.get("/faults", headers=HEADERS).status_code == 503


def test_fault_duration_is_bounded(client):
    for body in [{"error_rate": 0.5, "duration_seconds": 0}, {"error_rate": 0.5, "duration_seconds": 601}]:
        assert client.post("/faults/errors", json=body, headers=HEADERS).status_code == 422


# --- erreurs 5xx ----------------------------------------------------------------

def test_error_fault_returns_500_then_expires(client, clock, caplog):
    response = client.post("/faults/errors", json={"error_rate": 1.0, "duration_seconds": 30}, headers=HEADERS)
    assert response.status_code == 202
    assert client.get("/items").status_code == 500
    assert "Exception" in caplog.text

    clock.now += 31
    assert client.get("/items").status_code == 200
    assert client.get("/faults", headers=HEADERS).json()["active"] == []


def test_error_rate_is_partial(client):
    client.post("/faults/errors", json={"error_rate": 0.3, "duration_seconds": 60}, headers=HEADERS)
    codes = [client.get("/items").status_code for _ in range(200)]
    failure_ratio = codes.count(500) / len(codes)
    assert 0.15 < failure_ratio < 0.45


def test_reset_stops_everything(client):
    client.post("/faults/errors", json={"error_rate": 1.0, "duration_seconds": 60}, headers=HEADERS)
    client.post("/faults/reset", headers=HEADERS)
    assert client.get("/items").status_code == 200


# --- CPU et mémoire (horloge réelle, durées très courtes) -------------------------------

def _wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_cpu_fault_starts_and_stops_by_itself():
    manager = FaultManager()
    manager.start_cpu(workers=1, duration=0.3)
    assert [f["kind"] for f in manager.active()] == ["cpu"]
    assert _wait_until(lambda: manager.active() == [])


def test_memory_fault_allocates_then_releases():
    manager = FaultManager()
    manager.start_memory(mb_per_step=2, step_seconds=0.1, duration=2)
    assert _wait_until(lambda: manager.leaked_megabytes() >= 4)
    manager.reset()
    assert manager.leaked_megabytes() == 0
    assert manager.active() == []


def test_memory_fault_rejects_invalid_parameters():
    manager = FaultManager()
    with pytest.raises(ValueError):
        manager.start_memory(mb_per_step=500, step_seconds=1, duration=10)


def test_crash_needs_the_token_and_kills_the_process(client, monkeypatch):
    codes = []
    monkeypatch.setattr(FaultManager, "crash", lambda self: codes.append("crash"))
    assert client.post("/faults/crash").status_code in (401, 403)
    assert codes == []
    assert client.post("/faults/crash", headers=HEADERS).status_code == 202
    assert codes == ["crash"]


def test_crash_exits_like_a_sigkill():
    codes = []
    FaultManager().crash(delay_seconds=0.01, exit_process=codes.append)
    time.sleep(0.2)
    assert codes == [137]

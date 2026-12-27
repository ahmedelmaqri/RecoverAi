"""Lot 3.2 — collecte des métriques (cahier §5.4, §6.2, §9)."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    Application,
    ApplicationStatus,
    Container,
    Environment,
    HealthCheckResult,
    MetricSample,
)
from app.integrations.docker import (
    ContainerNotFoundError,
    DiscoveredContainer,
    DockerUnavailableError,
    ResourceUsage,
)
from app.integrations.docker.client import SdkDockerGateway, usage_from_stats
from app.modules.monitoring.collector import collect_once, count_log_patterns, purge_old_metrics

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
HEALTH_URL = "http://lab-api.test/health"
MB = 1024 * 1024


class FakeGateway:
    def __init__(self):
        self.states: dict[str, DiscoveredContainer] = {}
        self.usage: dict[str, ResourceUsage] = {}
        self.logs: dict[str, str] = {}
        self.unavailable = False
        self.stats_error = False
        self.log_calls: list[tuple[str, datetime]] = []

    def _check(self):
        if self.unavailable:
            raise DockerUnavailableError("Docker est injoignable")

    def inspect_container(self, docker_id):
        self._check()
        if docker_id not in self.states:
            raise ContainerNotFoundError("introuvable")
        return self.states[docker_id]

    def container_stats(self, docker_id):
        self._check()
        if self.stats_error:
            raise DockerUnavailableError("stats indisponibles")
        return self.usage[docker_id]

    def container_logs(self, docker_id, since, *, until=None):
        self._check()
        self.log_calls.append((docker_id, since))
        return self.logs.get(docker_id, "")


def state(docker_id, status="running", **kwargs):
    return DiscoveredContainer(docker_id=docker_id, name=docker_id, image="img", state=status, **kwargs)


def http_client(status_code=200, body=None, error=None):
    def handler(request):
        if error:
            raise error
        return httpx.Response(status_code, json=body if body is not None else {"status": "ok"})

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def lab(db_session: Session, seeded_users):
    """Application validée (api surveillée + health check, db surveillée, load non surveillé)
    et une application en attente dont le conteneur est marqué surveillé (ne doit pas être collecté)."""
    env = db_session.execute(select(Environment).where(Environment.name == "production")).scalar_one()
    validated = Application(name="recoverai-lab", compose_project="recoverai-lab", environment=env,
                            status=ApplicationStatus.VALIDATED)
    pending = Application(name="other", compose_project="other", environment=env, status=ApplicationStatus.PENDING)
    containers = {
        "api": Container(application=validated, docker_id="api", name="lab-api", image="img", state="running",
                         is_monitored=True, labels={"recoverai.healthcheck.url": HEALTH_URL}),
        "db": Container(application=validated, docker_id="db", name="lab-db", image="img", state="running",
                        is_monitored=True, labels={}),
        "load": Container(application=validated, docker_id="load", name="lab-load", image="img", state="running",
                          is_monitored=False, labels={}),
        "pending": Container(application=pending, docker_id="pending", name="x", image="img", state="running",
                             is_monitored=True, labels={}),
        "gone": Container(application=validated, docker_id="gone", name="old", image="img", state="removed",
                          is_monitored=True, labels={}),
    }
    db_session.add_all([validated, pending, *containers.values()])
    db_session.commit()
    return containers


@pytest.fixture
def gateway():
    fake = FakeGateway()
    fake.states = {"api": state("api", health="healthy"), "db": state("db")}
    fake.usage = {
        "api": ResourceUsage(cpu_percent=12.5, memory_usage_bytes=64 * MB, memory_limit_bytes=256 * MB),
        "db": ResourceUsage(cpu_percent=1.0, memory_usage_bytes=32 * MB, memory_limit_bytes=256 * MB),
    }
    fake.logs = {"api": "INFO ok\nERROR boom\nTraceback Exception: x\nconnection refused\nread timed out\n"}
    return fake


def samples(db: Session, container: Container) -> list[MetricSample]:
    return db.execute(
        select(MetricSample).where(MetricSample.container_id == container.id).order_by(MetricSample.collected_at)
    ).scalars().all()


# --- sélection ----------------------------------------------------------------

def test_only_monitored_containers_of_validated_apps(db_session, lab, gateway):
    summary = collect_once(db_session, gateway, http_client(), now=NOW)
    assert summary.containers == 2
    assert summary.ok == 2
    collected = {c for (c,) in db_session.execute(select(MetricSample.container_id))}
    assert collected == {lab["api"].id, lab["db"].id}


# --- valeurs -------------------------------------------------------------------

def test_running_container_sample(db_session, lab, gateway):
    collect_once(db_session, gateway, http_client(), now=NOW)
    (sample,) = samples(db_session, lab["api"])
    assert sample.status == "ok" and sample.error is None
    assert sample.state == "running" and sample.health == "healthy"
    assert sample.cpu_percent == 12.5
    assert sample.memory_percent == 25.0
    assert sample.log_error_count == 1
    assert sample.log_exception_count == 1
    assert sample.log_connection_refused_count == 1
    assert sample.log_timeout_count == 1


def test_stopped_container_has_null_resources_not_zero(db_session, lab, gateway):
    gateway.states["db"] = state("db", status="exited", exit_code=137, oom_killed=True)
    collect_once(db_session, gateway, http_client(), now=NOW)
    (sample,) = samples(db_session, lab["db"])
    assert sample.status == "ok"
    assert sample.state == "exited"
    assert sample.exit_code == 137 and sample.oom_killed is True
    assert sample.cpu_percent is None and sample.memory_percent is None
    db_session.refresh(lab["db"])
    assert lab["db"].state == "exited"


def test_stats_failure_is_partial_and_explicit(db_session, lab, gateway):
    gateway.stats_error = True
    summary = collect_once(db_session, gateway, http_client(), now=NOW)
    assert summary.partial == 2
    (sample,) = samples(db_session, lab["api"])
    assert sample.status == "partial"
    assert "stats" in sample.error
    assert sample.cpu_percent is None
    assert sample.state == "running"


def test_empty_docker_stats_does_not_interrupt_collection(db_session, lab, gateway, monkeypatch):
    from requests.exceptions import JSONDecodeError

    # Une recréation entre inspect et stats peut laisser une réponse vide.
    sdk = SdkDockerGateway()
    api, db = Mock(), Mock()
    api.stats.side_effect = JSONDecodeError("Expecting value", "", 0)
    db.stats.return_value = {"memory_stats": {"usage": 32 * MB, "limit": 256 * MB}}
    monkeypatch.setattr(sdk, "_get", {"api": api, "db": db}.__getitem__)
    monkeypatch.setattr(gateway, "container_stats", sdk.container_stats)

    summary = collect_once(db_session, gateway, http_client(), now=NOW)
    assert (summary.partial, summary.ok, summary.health_checks) == (1, 1, 1)
    sample = samples(db_session, lab["api"])[0]
    assert sample.status == "partial" and "stats" in sample.error
    assert sample.cpu_percent is None and sample.memory_usage_bytes is None
    assert samples(db_session, lab["db"])[0].memory_usage_bytes == 32 * MB


def test_docker_unavailable_is_recorded_as_error(db_session, lab, gateway):
    gateway.unavailable = True
    summary = collect_once(db_session, gateway, http_client(), now=NOW)
    assert summary.error == 2
    (sample,) = samples(db_session, lab["db"])
    assert sample.status == "error"
    assert "injoignable" in sample.error
    assert sample.state is None and sample.cpu_percent is None and sample.log_error_count is None


def test_logs_read_since_previous_collection(db_session, lab, gateway):
    collect_once(db_session, gateway, http_client(), now=NOW)
    collect_once(db_session, gateway, http_client(), now=NOW + timedelta(seconds=15))
    api_calls = [since for docker_id, since in gateway.log_calls if docker_id == "api"]
    assert api_calls[0] == NOW - timedelta(seconds=15)
    assert api_calls[1] == NOW


def test_log_retry_uses_recent_entries_and_does_not_double_count(db_session, lab, gateway, monkeypatch):
    sdk = SdkDockerGateway()
    api, db = Mock(), Mock()
    monkeypatch.setattr(sdk, "_get", {"api": api, "db": db}.__getitem__)
    monkeypatch.setattr(gateway, "container_logs", sdk.container_logs)
    db.logs.return_value = b""
    lines = (
        b"2026-12-02T11:59:45.100000000Z ERROR before window\n"
        b"2026-12-02T11:59:45.500000000Z ERROR connection refused\n"
        b"2026-12-02T12:00:00.499999999Z ERROR timeout\n"
        b"2026-12-02T12:00:00.500000000Z ERROR next window\n"
    )
    api.logs.side_effect = [
        b"2026-12-02T11:59:46Z ERROR partial\nError grabbing logs: invalid character '\\x00'\n",
        lines, lines,
    ]
    now = NOW + timedelta(milliseconds=500)
    collect_once(db_session, gateway, http_client(), now=now)
    collect_once(db_session, gateway, http_client(), now=now + timedelta(seconds=15))
    first, second = samples(db_session, lab["api"])
    assert first.status == second.status == "ok"
    assert (first.log_error_count, second.log_error_count) == (2, 1)
    assert first.log_connection_refused_count == first.log_timeout_count == 1
    assert api.logs.call_args_list[1].kwargs["tail"] > 0
    assert api.logs.call_args_list[1].kwargs["since"] == now - timedelta(seconds=15)
    assert samples(db_session, lab["db"])[0].log_error_count == 0


@pytest.mark.parametrize("failure", ["daemon", "transport", "truncated", "malformed"])
def test_unreadable_logs_never_become_zero(db_session, lab, gateway, monkeypatch, failure):
    from requests.exceptions import ReadTimeout

    sdk = SdkDockerGateway()
    api, db = Mock(), Mock()
    monkeypatch.setattr(sdk, "_get", {"api": api, "db": db}.__getitem__)
    monkeypatch.setattr(gateway, "container_logs", sdk.container_logs)
    monkeypatch.setattr("app.integrations.docker.client.LOG_RETRY_LIMIT", 2)
    db.logs.return_value = b""
    error = b"Error grabbing logs: private text"
    if failure == "daemon":
        api.logs.return_value = error
    elif failure == "transport":
        api.logs.side_effect = ReadTimeout("private text")
    elif failure == "truncated":
        api.logs.side_effect = [error, b"2026-12-02T11:59:55Z INFO ok\n" * 2]
    else:
        api.logs.return_value = b"invalid private text"
    summary = collect_once(db_session, gateway, http_client(), now=NOW)
    assert (summary.partial, summary.ok, summary.health_checks) == (1, 1, 1)
    sample = samples(db_session, lab["api"])[0]
    assert sample.status == "partial" and "logs" in sample.error and "private" not in sample.error
    assert sample.log_error_count is sample.log_exception_count is None
    assert sample.log_connection_refused_count is sample.log_timeout_count is None


def test_docker_error_is_not_a_live_log_or_an_application_message(monkeypatch):
    sdk = SdkDockerGateway()
    container = Mock()
    monkeypatch.setattr(sdk, "_get", lambda _: container)
    container.logs.return_value = b"Error grabbing logs: private text"
    with pytest.raises(DockerUnavailableError, match="illisible"):
        sdk.tail_logs("api", 10)
    container.logs.return_value = b"2026-12-02T12:00:00Z Error grabbing logs: application\n"
    assert sdk.container_logs("api", NOW) == "Error grabbing logs: application"


def test_count_log_patterns():
    logs = "ERROR a\nerror lower\nValueError: x\nException\nConnection Refused\nTimeout\nTIMED OUT\n"
    assert count_log_patterns(logs) == {
        "log_error_count": 1,
        "log_exception_count": 1,
        "log_connection_refused_count": 1,
        "log_timeout_count": 2,
    }


# --- health checks ----------------------------------------------------------------

def _check(db: Session, container: Container) -> HealthCheckResult:
    return db.execute(select(HealthCheckResult).where(HealthCheckResult.container_id == container.id)).scalar_one()


def test_health_check_ok_with_dependencies(db_session, lab, gateway):
    body = {"status": "ok", "dependencies": {"lab-db": "up"}}
    summary = collect_once(db_session, gateway, http_client(200, body), now=NOW)
    assert summary.health_checks == 1  # seul lab-api a un label de health check
    check = _check(db_session, lab["api"])
    assert check.success is True and check.status_code == 200
    assert check.latency_ms is not None
    assert check.dependencies == {"lab-db": "up"}


def test_health_check_dependency_down(db_session, lab, gateway):
    body = {"detail": {"status": "degraded", "dependencies": {"lab-db": "down"}}}
    collect_once(db_session, gateway, http_client(503, body), now=NOW)
    check = _check(db_session, lab["api"])
    assert check.success is False and check.status_code == 503
    assert check.dependencies == {"lab-db": "down"}


def test_health_check_unreachable(db_session, lab, gateway):
    collect_once(db_session, gateway, http_client(error=httpx.ConnectError("refused")), now=NOW)
    check = _check(db_session, lab["api"])
    assert check.success is False
    assert check.status_code is None and check.latency_ms is None
    assert "ConnectError" in check.error


# --- rétention -------------------------------------------------------------------

def test_purge_keeps_seven_days(db_session, lab, gateway):
    collect_once(db_session, gateway, http_client(), now=NOW - timedelta(days=8))
    collect_once(db_session, gateway, http_client(), now=NOW - timedelta(days=1))
    deleted = purge_old_metrics(db_session, now=NOW)
    assert deleted == 3  # 2 mesures + 1 health check de J-8
    assert len(samples(db_session, lab["api"])) == 1


# --- calcul des stats Docker --------------------------------------------------------

def test_usage_from_docker_stats():
    stats = {
        "cpu_stats": {"cpu_usage": {"total_usage": 2_000_000}, "system_cpu_usage": 20_000_000, "online_cpus": 2},
        "precpu_stats": {"cpu_usage": {"total_usage": 1_000_000}, "system_cpu_usage": 10_000_000},
        "memory_stats": {"usage": 100 * MB, "limit": 200 * MB, "stats": {"inactive_file": 20 * MB}},
    }
    usage = usage_from_stats(stats)
    assert usage.cpu_percent == 20.0
    assert usage.memory_usage_bytes == 80 * MB
    assert usage.memory_percent == 40.0


def test_usage_from_incomplete_stats_is_none():
    usage = usage_from_stats({"cpu_stats": {}, "precpu_stats": {}, "memory_stats": {}})
    assert usage.cpu_percent is None
    assert usage.memory_usage_bytes is None
    assert usage.memory_percent is None


# --- API -------------------------------------------------------------------------

async def test_overview_and_metrics_endpoints(client: AsyncClient, operator_headers, db_session, lab, gateway):
    now = datetime.now(timezone.utc)
    collect_once(db_session, gateway, http_client(), now=now - timedelta(seconds=15))
    collect_once(db_session, gateway, http_client(), now=now)

    response = await client.get("/api/v1/monitoring/overview", headers=operator_headers)
    assert response.status_code == 200
    overview = {c["name"]: c for c in response.json()}
    assert set(overview) == {"lab-api", "lab-db"}
    assert overview["lab-api"]["latest_sample"]["cpu_percent"] == 12.5
    assert overview["lab-api"]["latest_health_check"]["success"] is True
    assert overview["lab-db"]["latest_health_check"] is None

    response = await client.get(
        f"/api/v1/monitoring/containers/{lab['api'].id}/metrics?minutes=5", headers=operator_headers
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["samples"]) == 2 and len(body["health_checks"]) == 2
    assert body["samples"][0]["collected_at"] < body["samples"][1]["collected_at"]


async def test_monitoring_requires_auth_and_existing_container(client: AsyncClient, operator_headers):
    assert (await client.get("/api/v1/monitoring/overview")).status_code == 401
    response = await client.get("/api/v1/monitoring/containers/999/metrics", headers=operator_headers)
    assert response.status_code == 404


# --- Celery ------------------------------------------------------------------------

def test_celery_schedule_and_tasks():
    from app.workers import tasks  # noqa: F401  (enregistre les tâches)
    from app.workers.celery_app import celery_app

    schedule = celery_app.conf.beat_schedule
    assert schedule["collect-metrics"]["schedule"].run_every.total_seconds() == 15.0
    assert schedule["collect-metrics"]["task"] == "recoverai.collect_metrics"
    assert schedule["discover-containers"]["schedule"] == 300.0
    assert schedule["purge-old-metrics"]["schedule"] == 86400.0
    for name in ("recoverai.collect_metrics", "recoverai.discover_containers", "recoverai.purge_old_metrics"):
        assert name in celery_app.tasks


@pytest.fixture
def log_gateway():
    from app.integrations.docker import get_docker_gateway
    from app.main import app

    gateway = Mock()
    app.dependency_overrides[get_docker_gateway] = lambda: gateway
    try:
        yield gateway
    finally:
        app.dependency_overrides.pop(get_docker_gateway)


async def test_logs_require_admin_and_monitored_target(client, admin_headers, operator_headers, lab, log_gateway, db_session):
    def url(key):
        return f"/api/v1/monitoring/containers/{lab[key].id}/logs"

    assert (await client.get(url("api"))).status_code == 401
    assert (await client.get(url("api"), headers=operator_headers)).status_code == 403
    for key in ("load", "pending", "gone"):
        assert (await client.get(url(key), headers=admin_headers)).status_code == 404
    for limit in (0, 201):
        assert (await client.get(url("api") + f"?limit={limit}", headers=admin_headers)).status_code == 422
    lab["api"].labels = {"recoverai.ignore": "true"}
    db_session.commit()
    assert (await client.get(url("api"), headers=admin_headers)).status_code == 404
    log_gateway.tail_logs.assert_not_called()


async def test_logs_tail_levels_and_masking(client, admin_headers, lab, log_gateway):
    log_gateway.tail_logs.return_value = (
        "oldest\n2026-01-02T05:03:04.123456789Z INFO: GET /health HTTP/1.1\" 503 Unavailable\n"
        "2026-01-02T05:03:05Z \x1b[31mWARNING\x1b[0m timeout\n"
        "2026-01-02T05:03:06Z Authorization: Bearer privatevalue\n"
        "2026-01-02T05:03:07Z INFO worker ready\n"
    )
    response = await client.get(f"/api/v1/monitoring/containers/{lab['api'].id}/logs?limit=4", headers=admin_headers)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    log_gateway.tail_logs.assert_called_once_with("api", 4)
    lines = response.json()["lines"]
    assert [line["level"] for line in lines] == ["error", "warn", "other", "info"]
    assert lines[0]["at"].startswith("2026-01-02T05:03:04")
    assert lines[1]["message"] == "WARNING timeout"
    assert "privatevalue" not in response.text and "oldest" not in response.text


def test_sensitive_log_lines_are_withheld():
    from app.modules.monitoring.logs import safe_message

    for text in ('{"password": "do not show"}', "postgres://user:pass@db", "GET /?x=abc", "X-Api-Key: foo",
                 "cookie: session=foo", "token=foo", "-----BEGIN PRIVATE KEY-----", "x" * 5000):
        assert "masqu" in safe_message(text)
    assert safe_message('INFO "GET /items?limit=20&token=foo HTTP/1.1" 200') == 'INFO "GET /items?[masqué] HTTP/1.1" 200'


async def test_logs_do_not_leak_docker_errors(client, admin_headers, lab, log_gateway):
    for exc, code in [(ContainerNotFoundError, 404), (DockerUnavailableError, 503)]:
        log_gateway.tail_logs.side_effect = exc("private daemon address")
        response = await client.get(f"/api/v1/monitoring/containers/{lab['db'].id}/logs", headers=admin_headers)
        assert response.status_code == code and "private daemon" not in response.text

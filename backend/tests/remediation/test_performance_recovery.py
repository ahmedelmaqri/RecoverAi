"""De la détection réelle par z-score à la résolution, avec des mesures simulées."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import AuditLog, HealthCheckResult, Incident, MetricSample, RemediationExecution
from app.modules.detection import zscore
from app.modules.detection.service import detect_once
from app.modules.incidents import lifecycle as L
from app.modules.incidents.service import change_status
from app.modules.remediation import catalog, executor, service, statuses
from app.modules.remediation.recovery import reconcile
from tests.remediation.conftest import HEALTH

NORMAL = dict(cpu_percent=10.0, memory_percent=40.0, log_error_count=0, latency_ms=15.0)
HIGH = dict(cpu_percent=95.0, memory_percent=98.0, log_error_count=100, latency_ms=1500.0)
START = datetime.now(timezone.utc) - timedelta(minutes=5)


def reading(lab, seconds, *, target=None, probe=True, healthy=True, **values):
    at = START + timedelta(seconds=seconds)
    target = target or lab.api
    metrics = NORMAL | values
    latency = metrics.pop("latency_ms")
    lab.db.add(MetricSample(container_id=target.id, collected_at=at, status="ok",
                            state="running", restart_count=0, **metrics))
    if probe:
        lab.db.add(HealthCheckResult(container_id=target.id, checked_at=at, url=HEALTH, success=healthy,
                                     latency_ms=latency, status_code=200 if healthy else 503,
                                     dependencies={"db": "up" if healthy else "down"}))
    return at


def anomaly(lab, **options):
    settings = get_settings()
    for i in range(settings.baseline_min_samples + settings.zscore_m + 1):
        offset = -15 * (settings.baseline_min_samples + settings.zscore_m - i)
        values = options if i > settings.baseline_min_samples else {}
        if "cpu_percent" in options and offset >= -60:
            values = {"cpu_percent": options["cpu_percent"], **values}
        reading(lab, offset, probe=bool(lab.api.labels), **values)
        if values:
            lab.db.commit()
            detect_once(lab.db, [lab.api])
    return lab.db.scalars(select(Incident)).one()


@pytest.mark.parametrize("metric", HIGH)
def test_performance_alone_recovers_after_60_seconds(make_lab, docker, metric):
    lab = make_lab("production")
    lab.api.is_remediation_allowed = False
    if metric != "latency_ms":
        lab.api.labels = {}
    incident = anomaly(lab, **{metric: HIGH[metric]})
    alert, = incident.alerts
    assert alert.code == metric and alert.evidence["docker_id"] == lab.api.docker_id
    if metric == "cpu_percent":
        assert alert.detector == "rule" and alert.evidence["duration_seconds"] == 60
    else:
        assert alert.evidence["baseline_mad"] == zscore.METRICS[metric]
    change_status(lab.db, incident, L.INVESTIGATING, None, manual=False)
    for seconds in (15, 30, 45, 60, 74, 75):
        now = reading(lab, seconds, probe=bool(lab.api.labels))
        lab.db.commit()
        detect_once(lab.db, [lab.api])
        reconcile(lab.db, docker, now)
        assert incident.status == (L.RESOLVED if seconds == 75 else L.INVESTIGATING)
    reconcile(lab.db, docker, now)
    assert zscore.LABELS[metric] in incident.events[-1].comment
    audit = lab.db.scalars(select(AuditLog).filter_by(action="incident.recovered_externally")).one()
    assert audit.details == {"stable_seconds": 60, "metrics": [metric]}
    assert not docker.calls and not lab.db.scalar(select(RemediationExecution.id))


@pytest.mark.parametrize("metric", HIGH)
def test_missing_value_or_another_spike_resets_entire_window(make_lab, docker, metric):
    lab = make_lab()
    incident = anomaly(lab, **HIGH)
    assert {a.code for a in incident.alerts} == set(HIGH)
    for seconds in range(15, 166, 15):
        values = {}
        if seconds == 45:
            values[metric] = None
        if seconds == 90:
            values[metric] = HIGH[metric]
        now = reading(lab, seconds, **values)
        lab.db.commit()
        reconcile(lab.db, docker, now)
        assert (incident.status == L.RESOLVED) == (seconds == 165)


def test_clipped_zscore_does_not_inflate_tolerance(make_lab, docker):
    lab = make_lab()
    incident = anomaly(lab, latency_ms=1500)
    assert incident.alerts[0].zscore == 50
    for seconds in range(15, 76, 15):
        now = reading(lab, seconds, latency_ms=67.27)
    lab.db.commit()
    reconcile(lab.db, docker, now)
    assert incident.status == L.DETECTED


def test_mixed_outage_and_cpu_require_both_to_recover(make_lab, docker):
    lab = make_lab()
    incident = anomaly(lab, cpu_percent=95, healthy=False)
    assert {"cpu_percent", "HTTP_ERROR", "DEPENDENCY_DOWN"} <= {a.code for a in incident.alerts}
    for seconds in range(15, 181, 15):
        now = reading(lab, seconds, healthy=seconds > 45, cpu_percent=95 if 45 < seconds <= 105 else 10)
        lab.db.commit()
        reconcile(lab.db, docker, now)
        assert (incident.status == L.RESOLVED) == (seconds == 180)


def test_two_containers_recover_on_their_own_baselines(make_lab, docker):
    lab = make_lab()
    incident = anomaly(lab, memory_percent=95)
    for i in range(-50, 1):
        reading(lab, i * 15, target=lab.database, probe=False, memory_percent=65 if i < -2 else 20)
    lab.db.commit()
    detect_once(lab.db, [lab.database])
    lab.db.expire_all()
    assert {a.container_id for a in incident.alerts} == {lab.api.id, lab.database.id}
    for seconds in range(15, 151, 15):
        now = reading(lab, seconds)
        reading(lab, seconds, target=lab.database, probe=False, memory_percent=10 if seconds <= 75 else 65)
        lab.db.commit()
        reconcile(lab.db, docker, now)
        assert (incident.status == L.RESOLVED) == (seconds == 150)


@pytest.mark.parametrize("block", ["pending", "manual", "old", "replaced", "probe", "missing_sample"])
def test_resolution_preserves_approvals_and_requires_complete_evidence(make_lab, docker, seeded_users, sent, block):
    lab = make_lab("production")
    incident = anomaly(lab, cpu_percent=95.0)
    if block == "pending":
        request = service.request_remediation(lab.db, incident, catalog.RESTART, lab.api, docker, sent.append)
    elif block == "manual":
        change_status(lab.db, incident, L.INVESTIGATING, seeded_users["operator"])
    elif block == "old":
        alert = incident.alerts[0]
        alert.evidence = {k: v for k, v in alert.evidence.items() if k not in ("docker_id", "baseline_mad")}
    elif block == "replaced":
        lab.api.docker_id = "c" * 64
    for seconds in range(15, 76, 15):
        if block == "missing_sample" and seconds == 45:
            continue
        now = reading(lab, seconds, probe=block != "probe" or seconds != 45)
    lab.db.commit()
    reconcile(lab.db, docker, now)
    assert incident.status != L.RESOLVED and not sent and not docker.calls
    if block == "pending":
        assert request.approval.status == service.PENDING and incident.status == L.AWAITING_APPROVAL


def test_approved_repair_still_waits_for_latency_and_memory(make_lab, docker, sent, seeded_users, clock):
    lab = make_lab("production")
    incident = anomaly(lab, latency_ms=1500, memory_percent=98)
    action = service.request_remediation(lab.db, incident, catalog.RESTART, lab.api, docker, sent.append)
    assert action.approval.status == service.PENDING and not sent
    service.approve(lab.db, action.approval.id, seeded_users["admin"], None, docker, sent.append)
    clock.current = START + timedelta(seconds=15)
    executor.execute(lab.db, action.id, docker, docker, docker.http(), clock)
    assert action.status == statuses.SERVICE_RECOVERED
    assert incident.status == L.INVESTIGATING
    for seconds in range(30, 166, 15):
        now = reading(lab, seconds, latency_ms=67.27 if seconds <= 90 else 15)
        lab.db.commit()
        reconcile(lab.db, docker, now)
        assert (incident.status == L.RESOLVED) == (seconds == 165)
    assert "Aucune réparation" not in incident.events[-1].comment
    assert "latence" in incident.events[-1].comment and "mémoire" in incident.events[-1].comment
    assert lab.db.scalar(select(AuditLog.id).filter_by(action="incident.performance_recovered"))
    assert not lab.db.scalar(select(AuditLog.id).filter_by(action="incident.recovered_externally"))
    assert len(docker.calls) == len(sent) == 1

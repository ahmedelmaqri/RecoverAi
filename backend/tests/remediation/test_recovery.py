"""Collectes datées et Docker simulé. Aucune panne réelle ni attente murale."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.exceptions import PreconditionFailedException
from app.database.models import Alert, AuditLog, Diagnosis, HealthCheckResult, Incident, MetricSample, RemediationExecution
from app.modules.detection.rules import REPEATED_FAILURE
from app.modules.detection.service import detect_once
from app.modules.incidents import lifecycle as L
from app.modules.incidents.service import change_status
from app.modules.remediation import catalog, executor, service
from app.modules.remediation import statuses as S
from app.modules.remediation.recovery import reconcile
from tests.remediation.conftest import API_ID, HEALTH


def sample(lab, at, state="running", *, target=None, restarts=0, health=None, status="ok", check="up"):
    target = target or lab.api
    target.state = state
    lab.db.add(MetricSample(container_id=target.id, collected_at=at, state=state, restart_count=restarts,
                            health=health, exit_code=1 if state == "exited" else None, status=status))
    if target == lab.api and check is not None:
        lab.db.add(HealthCheckResult(container_id=target.id, checked_at=at, url=HEALTH,
                                     success=check != "error", status_code=503 if check == "error" else 200,
                                     dependencies={} if check == "absent" else {"lab-db": check}))


def outage(lab, docker, at):
    docker.states[API_ID] = "exited"
    sample(lab, at - timedelta(seconds=15))
    sample(lab, at, "exited", check="error")
    lab.db.commit()
    detect_once(lab.db, [lab.api])
    return lab.db.scalars(select(Incident)).one()


def policy_request(lab, docker, sent, incident):
    return service.propose_starts(lab.db, incident, docker, sent.append)


async def test_cancel_start_then_resolve_after_full_minute(make_lab, docker, sent, api, admin_headers):
    lab = make_lab("production")
    now = datetime.now(timezone.utc)
    incident = outage(lab, docker, now - timedelta(seconds=110))
    execution = policy_request(lab, docker, sent, incident)
    reconcile(lab.db, docker, now)
    assert execution.approval.status == service.PENDING
    docker.states[API_ID] = "running"
    for age in [60, 45, 30, 15, 1, 0]:
        at = now - timedelta(seconds=age)
        sample(lab, at)
        lab.db.commit()
        reconcile(lab.db, docker, at)
        assert execution.approval.status == service.CANCELLED and execution.status == S.CANCELLED
        assert execution.approval.decided_by_id is None
        assert incident.status == (L.INVESTIGATING if age else L.RESOLVED)
    reconcile(lab.db, docker, now)
    assert not docker.calls and not sent and execution.executed_at is None
    assert "60 secondes" in incident.events[-1].comment
    actions = lab.db.scalars(select(AuditLog.action)).all()
    assert actions.count("incident.recovered_externally") == actions.count("remediation.cancelled") == 1
    pending = await api.get("/api/v1/approvals?status=PENDING", headers=admin_headers)
    assert pending.json()["total"] == 0


@pytest.mark.parametrize("problem", ["down", "absent", "error", "missing", "partial", "unhealthy",
                                     "restart", "gap", "stale", "other", "identity", "manual", "no_probe"])
def test_no_false_recovery(make_lab, docker, seeded_users, problem):
    lab = make_lab("testing")
    now = datetime.now(timezone.utc)
    incident = outage(lab, docker, now - timedelta(seconds=100))
    if problem == "manual":
        change_status(lab.db, incident, L.INVESTIGATING, seeded_users["operator"])
    if problem == "identity":
        lab.api.docker_id = "c" * 64
    if problem == "no_probe":
        lab.api.labels = {}
    if problem == "other":
        sample(lab, now - timedelta(seconds=90), "exited", target=lab.database)
        lab.db.commit()
        detect_once(lab.db, [lab.database])
    for age in range(60, -1, -15):
        at = now - timedelta(seconds=age)
        if age == 30 and problem == "gap":
            continue
        bad = age == 30
        check = problem if bad and problem in ("absent", "down", "error") else "up"
        if problem == "no_probe" or (bad and problem == "missing"):
            check = None
        sample(lab, at, check=check, health="unhealthy" if bad and problem == "unhealthy" else None,
               restarts=int(age < 30 and problem == "restart"), status="partial" if bad and problem == "partial" else "ok")
    lab.db.commit()
    reconcile(lab.db, docker, now + timedelta(seconds=45 if problem == "stale" else 0))
    assert incident.status in (L.DETECTED, L.INVESTIGATING)


def test_native_health_and_recovery_without_repair_permission(make_lab, docker):
    lab = make_lab("production")
    lab.api.labels = {}
    lab.api.is_remediation_allowed = False
    now = datetime.now(timezone.utc)
    sample(lab, now - timedelta(seconds=80), check=None, health="unhealthy")
    lab.db.commit()
    detect_once(lab.db, [lab.api])
    for age in range(60, -1, -15):
        sample(lab, now - timedelta(seconds=age), health="healthy", check=None)
    lab.db.commit()
    reconcile(lab.db, docker, now)
    assert lab.db.scalar(select(Incident.status)) == L.RESOLVED
    assert not lab.db.scalar(select(RemediationExecution.id))


def test_does_not_cancel_approved_or_execute_on_its_own(make_lab, docker, sent, seeded_users):
    lab = make_lab("production")
    now = datetime.now(timezone.utc)
    incident = outage(lab, docker, now - timedelta(seconds=100))
    action = policy_request(lab, docker, sent, incident)
    service.approve(lab.db, action.approval.id, seeded_users["admin"], None, docker, sent.append)
    docker.states[API_ID] = "running"
    for age in range(60, -1, -15):
        sample(lab, now - timedelta(seconds=age))
    lab.db.commit()
    reconcile(lab.db, docker, now)
    assert action.approval.status == service.APPROVED and action.status == S.ACTION_APPROVED
    assert incident.status != L.RESOLVED and sent == [action.id] and not docker.calls


def failures(lab, docker, first=120):
    now = datetime.now(timezone.utc) - timedelta(seconds=40)
    for age in (first, 60, 0):
        sample(lab, now - timedelta(seconds=age + 15))
        sample(lab, now - timedelta(seconds=age), "exited", check="error")
    docker.states[API_ID] = "exited"
    lab.db.commit()
    detect_once(lab.db, [lab.api])
    return lab.db.scalar(select(Incident))


@pytest.mark.parametrize("environment", ["production", "testing", "development"])
def test_third_failure_requires_human_even_with_certain_diagnosis(make_lab, docker, sent, seeded_users, environment):
    lab = make_lab(environment)
    incident = failures(lab, docker)
    assert [a.code for a in incident.alerts].count(REPEATED_FAILURE) == 1
    assert "Intervention manuelle" in incident.title
    diagnosis = Diagnosis(cause="CONTAINER_CRASH", uncertain=False)
    assert service.propose_from_diagnosis(lab.db, incident, diagnosis, docker, sent.append) is None
    change_status(lab.db, incident, L.INVESTIGATING, None, manual=False)
    service.resume_starts(lab.db, docker, sent.append)
    with pytest.raises(PreconditionFailedException):
        service.request_remediation(lab.db, incident, catalog.START, lab.api, docker, sent.append)
    assert not sent and not lab.db.scalar(select(RemediationExecution.id))
    if environment == "production":
        action = service.request_remediation(lab.db, incident, catalog.START, lab.api, docker, sent.append,
                                             user=seeded_users["operator"])
        assert action.approval.status == service.PENDING and not sent


def test_window_excludes_old_failure_and_ignores_repeated_samples(make_lab, docker, sent):
    lab = make_lab("production")
    incident = failures(lab, docker, first=301)
    sample(lab, datetime.now(timezone.utc), "exited", check="error")
    lab.db.commit()
    detect_once(lab.db, [lab.api])
    assert not lab.db.scalar(select(Alert.id).where(Alert.code == REPEATED_FAILURE))
    assert policy_request(lab, docker, sent, incident).approval.status == service.PENDING


def test_native_restarts_block_queued_policy_action(make_lab, docker, sent, clock):
    lab = make_lab("testing")
    now = datetime.now(timezone.utc)
    incident = outage(lab, docker, now - timedelta(seconds=45))
    action = service.request_remediation(lab.db, incident, catalog.START, lab.api, docker, sent.append)
    sample(lab, now, "exited", restarts=3, check="error")
    lab.db.commit()
    detect_once(lab.db, [lab.api])
    executor.execute(lab.db, action.id, docker, docker, docker.http(), clock)
    assert action.status == S.CANCELLED and "répétitive" in action.error
    assert not docker.calls


def test_lost_probe_is_not_a_recovery_even_with_native_health(make_lab, docker):
    lab = make_lab("testing")
    lab.api.labels = {}
    now = datetime.now(timezone.utc)
    at = now - timedelta(seconds=130)
    sample(lab, at - timedelta(seconds=15))
    sample(lab, at, "exited", check=None)
    lab.db.commit()
    detect_once(lab.db, [lab.api])
    for age in range(60, -1, -15):
        sample(lab, now - timedelta(seconds=age), health="healthy", check=None)
    lab.db.commit()
    reconcile(lab.db, docker, now)
    assert lab.db.scalar(select(Incident.status)) == L.DETECTED


def test_bad_check_resets_timer_and_next_full_minute_resolves(make_lab, docker):
    lab = make_lab("testing")
    now = datetime.now(timezone.utc)
    incident = outage(lab, docker, now - timedelta(seconds=150))
    for age in range(120, -1, -15):
        at = now - timedelta(seconds=age)
        sample(lab, at, check="down" if age == 75 else "up")
        lab.db.commit()
        detect_once(lab.db, [lab.api])
        reconcile(lab.db, docker, at)
        assert (incident.status == L.RESOLVED) == (age == 0)


def test_repeated_failure_cancels_old_request_and_leaves_other_targets_available(make_lab, docker, sent):
    lab = make_lab("production")
    now = datetime.now(timezone.utc)
    incident = outage(lab, docker, now - timedelta(seconds=100))
    action = policy_request(lab, docker, sent, incident)
    for age in [70, 30]:
        sample(lab, now - timedelta(seconds=age + 15))
        sample(lab, now - timedelta(seconds=age), "exited", check="error")
    sample(lab, now - timedelta(seconds=30), target=lab.database)
    sample(lab, now, "exited", target=lab.database)
    docker.states[lab.database.docker_id] = "exited"
    lab.db.commit()
    detect_once(lab.db, [lab.api, lab.database])
    reconcile(lab.db, docker, now)
    assert action.status == S.CANCELLED and "répétitive" in action.error
    service.resume_starts(lab.db, docker, sent.append)
    pending = lab.db.scalars(select(RemediationExecution).where(RemediationExecution.status == S.ACTION_REQUESTED)).one()
    assert pending.container_id == lab.database.id and not docker.calls and not sent


@pytest.mark.parametrize("problem", [None, "down", "logs", "manual", "missing", "identity", "maintenance"])
def test_recovery_after_failed_verification(make_lab, docker, sent, clock, seeded_users, problem):
    lab = make_lab()
    incident = outage(lab, docker, clock.now() - timedelta(seconds=100))
    docker.api_answers = False
    action = service.request_remediation(lab.db, incident, catalog.START, lab.api, docker, sent.append)
    executor.execute(lab.db, action.id, docker, docker, docker.http(), clock)
    assert action.status == S.RECOVERY_FAILED and incident.status == L.INVESTIGATING
    failed_at = clock.now()
    error = action.error
    if problem == "manual":
        # L'opérateur a repris l'incident après la vérification.
        change_status(lab.db, incident, L.RESOLVED, seeded_users["operator"])
        change_status(lab.db, incident, L.REOPENED, seeded_users["operator"])
        change_status(lab.db, incident, L.INVESTIGATING, seeded_users["operator"])
    if problem == "identity":
        lab.api.docker_id = "c" * 64
    if problem == "maintenance":
        lab.api.maintenance = True
    for offset in (-15, 0, 15, 30, 45, 60):
        at = failed_at + timedelta(seconds=offset)
        bad = offset == 30
        check = "down" if bad and problem == "down" else "up"
        sample(lab, at, check=None if bad and problem == "missing" else check)
        row = lab.db.scalar(select(MetricSample).where(MetricSample.collected_at == at))
        row.log_error_count = int(bad and problem == "logs")
        lab.db.commit()
        if offset >= 0:
            reconcile(lab.db, docker, at)
            assert (incident.status == L.RESOLVED) == (offset == 60 and problem is None)
    reconcile(lab.db, docker, at)
    assert action.status == S.RECOVERY_FAILED and action.recovered_at is None
    assert action.error == error and not action.verification.recovered
    events = lab.db.scalars(select(AuditLog).where(AuditLog.action == "incident.recovered_after_failure")).all()
    assert len(events) == int(problem is None)
    if events:
        assert events[0].details["execution_id"] == action.id

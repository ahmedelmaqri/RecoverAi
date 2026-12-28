"""Arrêts de production sur des projets Compose, sans action Docker réelle."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.exceptions import PreconditionFailedException
from app.database.models import Container, Incident, MetricSample, RemediationExecution
from app.modules.detection.service import detect_once
from app.modules.diagnosis.service import diagnose_pending
from app.modules.incidents import lifecycle as L
from app.modules.remediation import catalog, executor, service
from app.modules.remediation import statuses as S
from tests.remediation.conftest import API_ID, DB_ID, HEALTH


@pytest.fixture
def prod(make_lab, docker):
    lab = make_lab("production")
    lab.api.service_name = "backend"
    lab.api.labels = {}
    lab.front = Container(application=lab.application, docker_id="f" * 64, name="front-1",
                          service_name="frontend", image="nginx", state="running",
                          is_monitored=True, is_remediation_allowed=True, labels={})
    docker.labels[lab.front.docker_id] = dict(docker.labels[API_ID])
    docker.states[lab.front.docker_id] = "running"
    lab.db.add(lab.front)
    lab.db.commit()
    return lab


def detect(lab, docker, targets, code=0, *, previous=True):
    now = datetime.now(timezone.utc) - timedelta(seconds=45)
    for target in targets:
        target.state = docker.states[target.docker_id] = "exited"
        if previous:
            lab.db.add(MetricSample(container_id=target.id, state="running", status="ok",
                                    collected_at=now - timedelta(seconds=15)))
        lab.db.add(MetricSample(container_id=target.id, state="exited", status="ok", exit_code=code, collected_at=now))
    lab.db.commit()
    detect_once(lab.db, targets)
    return lab.db.scalars(select(Incident)).one()


def collect(lab, docker, sent):
    def propose(db, incident, diagnosis):
        return service.propose_from_diagnosis(db, incident, diagnosis, docker, sent.append)
    diagnose_pending(lab.db, propose, docker, model_loader=lambda: None)
    service.resume_starts(lab.db, docker, sent.append)


def requests(lab):
    return lab.db.scalars(select(RemediationExecution).order_by(RemediationExecution.id)).all()


@pytest.mark.parametrize("role,code", [("database", 0), ("front", 143), ("api", 137), ("worker", 1)])
async def test_confirmed_exit_without_model_requires_approval(prod, docker, sent, role, code, api, admin_headers):
    target = prod.front if role == "worker" else getattr(prod, role)
    if role == "worker":
        target.service_name = "mail-worker"
    incident = detect(prod, docker, [target], code)
    collect(prod, docker, sent)
    collect(prod, docker, sent)
    action, = requests(prod)
    assert incident.status == L.AWAITING_APPROVAL
    assert action.origin == S.ORIGIN_POLICY and action.status == S.ACTION_REQUESTED
    assert action.action.code == catalog.START and action.container_id == target.id
    assert action.approval.status == service.PENDING and not sent and not docker.calls
    response = await api.get("/api/v1/approvals?status=PENDING", headers=admin_headers)
    pending, = response.json()["items"]
    assert pending["remediation"]["container_id"] == target.id
    assert pending["cause"] is None
    assert action.logs[0]["kind"] == "docker_stop" and target.name in action.logs[0]["message"]
    assert any(log["kind"] == "approval_warning" for log in action.logs) == (code in (0, 143))
    assert [r.container.id for r in service.recommend(prod.db, incident, "CPU_SATURATION", docker)] == [target.id]


@pytest.mark.parametrize("case", ["initial", "permission", "monitoring", "ignored", "other_project", "running", "created"])
def test_does_not_request_a_start_without_confirmed_authorized_exit(prod, docker, sent, case):
    detect(prod, docker, [prod.database], previous=case != "initial")
    if case == "permission":
        prod.database.is_remediation_allowed = False
    elif case == "monitoring":
        prod.database.is_remediation_allowed = False
        prod.database.is_monitored = False
    elif case == "ignored":
        docker.labels[DB_ID]["recoverai.ignore"] = "true"
    elif case == "other_project":
        docker.labels[DB_ID]["com.docker.compose.project"] = "other"
    elif case in ("running", "created"):
        docker.states[DB_ID] = case
    prod.db.commit()
    collect(prod, docker, sent)
    assert not requests(prod) and not sent and not docker.calls


def test_replaced_container_invalidates_approval(prod, docker, sent, seeded_users):
    detect(prod, docker, [prod.database])
    collect(prod, docker, sent)
    action, = requests(prod)
    prod.database.docker_id = "r" * 64
    docker.states[prod.database.docker_id] = "exited"
    docker.labels[prod.database.docker_id] = docker.labels[DB_ID]
    prod.db.commit()
    with pytest.raises(PreconditionFailedException):
        service.approve(prod.db, action.approval.id, seeded_users["admin"], None, docker, sent.append)
    assert action.status == S.CANCELLED and not sent


def test_grouped_stops_one_decision_each_no_replay_after_refusal(prod, docker, sent, seeded_users, clock):
    incident = detect(prod, docker, [prod.front, prod.api, prod.database])
    collect(prod, docker, sent)
    admin = seeded_users["admin"]
    first, = requests(prod)
    assert first.container_id == prod.database.id
    service.approve(prod.db, first.approval.id, admin, None, docker, sent.append)
    executor.execute(prod.db, first.id, docker, docker, docker.http(), clock)
    assert first.status == S.TECHNICAL_SUCCESS and first.finished_at
    assert docker.calls == [("start", DB_ID)] and incident.status == L.INVESTIGATING
    collect(prod, docker, sent)
    _, second = requests(prod)
    assert second.container_id == prod.api.id
    service.reject(prod.db, second.approval.id, admin, "Maintenance API")
    collect(prod, docker, sent)
    _, _, third = requests(prod)
    assert third.container_id == prod.front.id
    service.reject(prod.db, third.approval.id, admin, "Maintenance frontend")
    collect(prod, docker, sent)
    assert len(requests(prod)) == 3 and sent == [first.id]


def test_start_without_any_probe_stays_under_review(prod, docker, sent, seeded_users, clock):
    incident = detect(prod, docker, [prod.front])
    collect(prod, docker, sent)
    execution, = requests(prod)
    service.approve(prod.db, execution.approval.id, seeded_users["admin"], None, docker, sent.append)
    executor.execute(prod.db, execution.id, docker, docker, docker.http(), clock)
    assert docker.calls == [("start", prod.front.docker_id)]
    assert execution.status == S.TECHNICAL_SUCCESS and execution.finished_at
    assert not execution.recovered_at and incident.status == L.INVESTIGATING


@pytest.mark.parametrize("approve_front", [False, True])
def test_resolution_requires_all_stopped_services_to_return(prod, docker, sent, seeded_users, clock, approve_front):
    prod.api.labels = {"recoverai.healthcheck.url": HEALTH}
    worker = Container(application=prod.application, docker_id="b" * 64, name="worker-1",
                       service_name="worker", image="python", state="running",
                       is_monitored=True, is_remediation_allowed=True, labels={})
    docker.labels[worker.docker_id] = dict(docker.labels[API_ID])
    prod.db.add(worker)
    prod.db.commit()
    incident = detect(prod, docker, [prod.front, worker])
    collect(prod, docker, sent)
    admin = seeded_users["admin"]
    first, = requests(prod)
    assert first.container_id == prod.front.id
    if approve_front:
        service.approve(prod.db, first.approval.id, admin, None, docker, sent.append)
        executor.execute(prod.db, first.id, docker, docker, docker.http(), clock)
    else:
        service.reject(prod.db, first.approval.id, admin, "Maintenance frontend")
    collect(prod, docker, sent)
    _, second = requests(prod)
    assert second.container_id == worker.id
    service.approve(prod.db, second.approval.id, admin, None, docker, sent.append)
    executor.execute(prod.db, second.id, docker, docker, docker.http(), clock)
    if approve_front:
        assert second.status == S.SERVICE_RECOVERED and incident.status == L.RESOLVED
    else:
        assert not second.recovered_at and incident.status == L.INVESTIGATING
        assert docker.calls == [("start", worker.docker_id)]


def test_a_new_exit_invalidates_approval_even_when_container_id_matches(prod, docker, sent, seeded_users):
    detect(prod, docker, [prod.database])
    collect(prod, docker, sent)
    action, = requests(prod)
    now = datetime.now(timezone.utc)
    prod.db.add_all([
        MetricSample(container_id=prod.database.id, state="running", status="ok", collected_at=now - timedelta(seconds=15)),
        MetricSample(container_id=prod.database.id, state="exited", status="ok", exit_code=1, collected_at=now),
    ])
    prod.db.commit()
    detect_once(prod.db, [prod.database])
    with pytest.raises(PreconditionFailedException):
        service.approve(prod.db, action.approval.id, seeded_users["admin"], None, docker, sent.append)
    assert action.status == S.CANCELLED and not sent and not docker.calls

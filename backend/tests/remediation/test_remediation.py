"""Lot 6 — politique, approbations, préconditions, exécution et vérification (cahier §5.8 à §5.10)."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.exceptions import PreconditionFailedException
from app.database.models import ApplicationStatus, AuditLog, RemediationExecution
from app.integrations.docker.remediation import RemediationForbiddenError, refusal_reason
from app.modules.incidents import lifecycle as L
from app.modules.remediation import catalog, executor, service
from app.modules.remediation import statuses as S
from tests.remediation.conftest import API_ID, DB_ID

V1 = "/api/v1"


def request(lab, docker, sent, incident, code=catalog.START, container=None, user=None):
    return service.request_remediation(lab.db, incident, code, container or lab.database, docker, sent.append, user)


def run(lab, docker, clock, execution):
    return executor.execute(lab.db, execution.id, docker, docker, docker.http(), clock)


def audit_actions(db):
    return [a.action for a in db.execute(select(AuditLog).order_by(AuditLog.id)).scalars()]


# --- recommandations ----------------------------------------------------------------


def test_database_down_targets_the_database_never_an_api_restart(make_lab, docker):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    recs = service.recommend(lab.db, lab.incident(), "DEPENDENCY_DB_DOWN", docker)
    assert (recs[0].spec.code, recs[0].container.id) == (catalog.START, lab.database.id)
    assert not recs[0].blocked_by and recs[0].reason
    assert not any(r.spec.code == catalog.RESTART and r.container.id == lab.api.id for r in recs)


def test_unknown_cause_recommends_nothing(make_lab, docker):
    lab = make_lab()
    assert service.recommend(lab.db, lab.incident(), None, docker) == []
    assert service.recommend(lab.db, lab.incident(), "NORMAL", docker) == []


def test_every_catalogued_cause_uses_known_actions():
    for entries in catalog.CAUSES.values():
        assert all(code in catalog.ACTIONS_BY_CODE and 0 < fit <= 1 and reason for code, _, fit, reason in entries)


# --- politique ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "environment, code, target, needs_approval",
    [
        ("testing", catalog.START, "database", False),
        ("development", catalog.START, "database", False),
        ("production", catalog.START, "database", True),
        ("testing", catalog.RESTART, "api", False),
        ("testing", catalog.RESTART, "database", True),  # redémarrer une base : risque élevé
        ("testing", catalog.STOP, "api", True),
    ],
)
def test_policy_decides_between_automatic_and_approval(
    make_lab, docker, sent, environment, code, target, needs_approval
):
    lab = make_lab(environment)
    if code == catalog.START:
        docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident, code, getattr(lab, target))
    assert (execution.approval is not None) == needs_approval
    assert execution.status == (S.ACTION_REQUESTED if needs_approval else S.ACTION_APPROVED)
    assert sent == ([] if needs_approval else [execution.id])
    assert incident.status == (L.AWAITING_APPROVAL if needs_approval else L.DETECTED)
    assert docker.calls == []  # rien n'est exécuté dans la requête


# --- préconditions ------------------------------------------------------------------


@pytest.mark.parametrize("origin", ["policy", "user"])
def test_worker_cancels_when_policy_now_requires_approval(make_lab, docker, sent, clock, seeded_users, origin):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    user = seeded_users["operator"] if origin == "user" else None
    execution = request(lab, docker, sent, lab.incident(), user=user)
    assert execution.approval is None and sent == [execution.id]
    lab.application.environment.auto_remediate_low_risk = False
    lab.db.commit()

    run(lab, docker, clock, execution)
    assert not docker.calls and execution.attempts == 0
    assert execution.status == S.CANCELLED and "approbation" in execution.error
    assert execution.incident.status == L.INVESTIGATING
    assert "remediation.cancelled" in audit_actions(lab.db)


def test_worker_recalculates_risk_when_target_becomes_a_database(make_lab, docker, sent, clock):
    lab = make_lab()
    execution = request(lab, docker, sent, lab.incident(), catalog.RESTART, lab.api)
    assert sent == [execution.id] and execution.risk_level == catalog.LOW
    lab.api.image = "postgres:16"
    lab.db.commit()
    run(lab, docker, clock, execution)
    assert execution.status == S.CANCELLED and not docker.calls


def test_worker_rechecks_policy_before_retry(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    docker.fail = 1
    execution = request(lab, docker, sent, lab.incident())

    def disable_automatic(seconds):
        lab.application.environment.auto_remediate_low_risk = False
        lab.db.commit()

    clock.sleep = disable_automatic
    run(lab, docker, clock, execution)
    assert len(docker.calls) == execution.attempts == 1
    assert execution.status == S.EXECUTION_FAILED and "approbation" in execution.error


def test_worker_accepts_explicit_approval_under_strict_policy(make_lab, docker, sent, clock, seeded_users):
    lab = make_lab()
    lab.application.environment.auto_remediate_low_risk = False
    lab.db.commit()
    docker.states[DB_ID] = "exited"
    execution = request(lab, docker, sent, lab.incident())
    service.approve(lab.db, execution.approval.id, seeded_users["admin"], None, docker, sent.append)
    run(lab, docker, clock, execution)
    assert execution.status == S.SERVICE_RECOVERED
    assert docker.calls == [("start", DB_ID)]


def _not_validated(lab, docker):
    lab.application.status = ApplicationStatus.INACTIVE


def _not_allowed(lab, docker):
    lab.database.is_remediation_allowed = False


def _wrong_state(lab, docker):
    docker.states[DB_ID] = "running"


def _removed(lab, docker):
    del docker.states[DB_ID]


def _recoverai_itself(lab, docker):
    docker.labels[DB_ID] = {"com.docker.compose.project": "recoverai"}


def _other_project(lab, docker):
    docker.labels[DB_ID] = {"com.docker.compose.project": "shop"}


def _ignored(lab, docker):
    docker.labels[DB_ID]["recoverai.ignore"] = "true"


BLOCKERS = [_not_validated, _not_allowed, _wrong_state, _removed, _recoverai_itself, _other_project, _ignored]


@pytest.mark.parametrize("block", BLOCKERS)
def test_a_missing_precondition_refuses_the_request(make_lab, docker, sent, block):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    block(lab, docker)
    lab.db.commit()
    with pytest.raises(PreconditionFailedException):
        request(lab, docker, sent, incident)
    assert sent == [] and lab.db.execute(select(RemediationExecution)).first() is None


@pytest.mark.parametrize("block", BLOCKERS)
def test_an_approval_never_bypasses_a_precondition(make_lab, docker, sent, seeded_users, block):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    block(lab, docker)
    lab.db.commit()
    with pytest.raises(PreconditionFailedException):
        service.approve(lab.db, execution.approval.id, seeded_users["admin"], None, docker, sent.append)
    assert sent == [] and docker.calls == []
    assert (execution.status, execution.approval.status, incident.status) == (S.CANCELLED, "CANCELLED", L.INVESTIGATING)


@pytest.mark.parametrize("block", BLOCKERS)
def test_the_worker_rechecks_after_approval(make_lab, docker, sent, clock, seeded_users, block):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    service.approve(lab.db, execution.approval.id, seeded_users["admin"], None, docker, sent.append)
    assert sent == [execution.id]
    block(lab, docker)
    lab.db.commit()
    run(lab, docker, clock, execution)
    assert docker.calls == []
    assert (execution.status, incident.status) == (S.CANCELLED, L.INVESTIGATING)


def test_only_one_remediation_at_a_time_per_application(make_lab, docker, sent):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    request(lab, docker, sent, lab.incident())
    with pytest.raises(PreconditionFailedException, match="déjà en cours"):
        request(lab, docker, sent, lab.incident(), catalog.RESTART, lab.api)


def test_refusal_reason_protects_recoverai():
    project = "com.docker.compose.project"
    assert refusal_reason({project: "recoverai"}, "recoverai")
    assert refusal_reason({}, "shop")
    assert refusal_reason({project: "shop"}, "shop") is None


# --- exécution et vérification --------------------------------------------------------


def test_full_scenario_recovers_and_resolves(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    run(lab, docker, clock, execution)
    assert docker.calls == [("start", DB_ID)]
    assert execution.status == S.SERVICE_RECOVERED and execution.recovered_at
    assert incident.status == L.RESOLVED and incident.resolved_at
    assert execution.verification.recovered and len(execution.verification.checks) == 3
    path = [e.to_status for e in incident.events if e.kind == "status_changed"]
    assert path == [L.REMEDIATING, L.VERIFYING_RECOVERY, L.RESOLVED]
    assert audit_actions(lab.db) == [
        "remediation.requested", "remediation.approved_by_policy", "remediation.executed",
        "remediation.service_recovered",
    ]


def test_a_task_delivered_twice_acts_once(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    execution = request(lab, docker, sent, lab.incident())
    run(lab, docker, clock, execution)
    run(lab, docker, clock, execution)
    assert len(docker.calls) == 1


def test_an_unapproved_request_is_never_executed(make_lab, docker, sent, clock):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    execution = request(lab, docker, sent, lab.incident())
    run(lab, docker, clock, execution)
    assert docker.calls == [] and execution.status == S.ACTION_REQUESTED


def test_action_success_is_not_recovery(make_lab, docker, sent, clock):
    """Le conteneur redémarre mais l'API ne répond pas : jamais SERVICE_RECOVERED."""
    lab = make_lab()
    docker.api_answers = False
    incident = lab.incident()
    execution = request(lab, docker, sent, incident, catalog.RESTART, lab.api)
    run(lab, docker, clock, execution)
    assert execution.status == S.RECOVERY_FAILED and execution.recovered_at is None
    assert incident.status == L.INVESTIGATING
    assert not execution.verification.recovered and 60 <= clock.slept <= 70
    assert "http" in execution.error


def test_recovery_obeys_updated_timeout(make_lab, docker, sent, clock):
    from app.database.models import PlatformSettings

    lab = make_lab()
    lab.db.add(PlatformSettings(id=1, overrides={"remediation_verify_seconds": 17}))
    lab.db.commit()
    docker.api_answers = False
    execution = request(lab, docker, sent, lab.incident(), catalog.RESTART, lab.api)
    run(lab, docker, clock, execution)
    assert execution.status == S.RECOVERY_FAILED
    assert clock.slept == 17


def test_new_critical_errors_block_recovery(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.logs = "ERROR: connexion perdue\n"
    execution = request(lab, docker, sent, lab.incident(), catalog.RESTART, lab.api)
    run(lab, docker, clock, execution)
    assert execution.status == S.RECOVERY_FAILED and "errors" in execution.error


def test_container_not_in_expected_state(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    docker.no_effect = True
    execution = request(lab, docker, sent, lab.incident())
    run(lab, docker, clock, execution)
    assert execution.status == S.RECOVERY_FAILED


@pytest.mark.parametrize("failures, attempts, status", [(1, 2, S.SERVICE_RECOVERED), (9, 2, S.EXECUTION_FAILED)])
def test_attempts_are_limited(make_lab, docker, sent, clock, failures, attempts, status):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    docker.fail = failures
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    run(lab, docker, clock, execution)
    assert (len(docker.calls), execution.attempts, execution.status) == (attempts, attempts, status)
    if status == S.EXECUTION_FAILED:
        assert incident.status == L.INVESTIGATING


def test_a_security_refusal_is_never_retried(make_lab, docker, sent, clock):
    lab = make_lab()
    calls = []

    class Refusing:
        def restart(self, docker_id, project, timeout):
            calls.append(docker_id)
            raise RemediationForbiddenError("Refusé")

        start = stop = restart

    execution = request(lab, docker, sent, lab.incident(), catalog.RESTART, lab.api)
    executor.execute(lab.db, execution.id, docker, Refusing(), docker.http(), clock)
    assert len(calls) == 1 and execution.status == S.EXECUTION_FAILED


def test_stopping_a_container_is_not_a_recovery(make_lab, docker, sent, clock, seeded_users):
    lab = make_lab()
    incident = lab.incident()
    execution = request(lab, docker, sent, incident, catalog.STOP, lab.api, seeded_users["admin"])
    service.approve(lab.db, execution.approval.id, seeded_users["admin"], None, docker, sent.append)
    run(lab, docker, clock, execution)
    assert execution.status == S.TECHNICAL_SUCCESS and execution.recovered_at is None and execution.finished_at
    assert incident.status == L.INVESTIGATING
    # Terminée : elle ne bloque pas la suite.
    request(lab, docker, sent, incident, catalog.START, lab.api)


def test_health_check_action_touches_nothing(make_lab, docker, sent, clock):
    lab = make_lab()
    execution = request(lab, docker, sent, lab.incident(), catalog.HEALTH_CHECK, lab.api)
    run(lab, docker, clock, execution)
    assert docker.calls == [] and execution.status == S.SERVICE_RECOVERED


def test_success_rate_uses_past_results(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    run(lab, docker, clock, request(lab, docker, sent, lab.incident()))
    docker.states[DB_ID] = "exited"
    best = service.recommend(lab.db, lab.incident(), "DEPENDENCY_DB_DOWN", docker)[0]
    assert (best.success_rate, best.past_executions) == (1.0, 1)


def test_broker_failure_cancels_the_request(make_lab, docker):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    incident = lab.incident()

    def broken(_):
        raise ConnectionError("redis")

    with pytest.raises(Exception, match="injoignable"):
        service.request_remediation(lab.db, incident, catalog.START, lab.database, docker, broken)
    execution = lab.db.execute(select(RemediationExecution)).scalar_one()
    assert (execution.status, incident.status) == (S.CANCELLED, L.INVESTIGATING)


def test_stale_remediations_are_closed(make_lab, docker, sent, clock):
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    execution = request(lab, docker, sent, lab.incident())
    assert service.expire_stale(lab.db, clock.now()) == 0
    assert service.expire_stale(lab.db, clock.now() + timedelta(minutes=11)) == 1
    assert execution.status == S.CANCELLED
    run(lab, docker, clock, execution)  # la tâche arrive trop tard
    assert docker.calls == []


# --- API et rôles ---------------------------------------------------------------------


async def test_operator_requests_and_only_admin_decides(api, make_lab, docker, sent, operator_headers, admin_headers):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    incident = lab.incident("DEPENDENCY_DB_DOWN")
    recs = (await api.get(f"{V1}/incidents/{incident.id}/recommendations", headers=operator_headers)).json()
    assert recs[0]["action_code"] == catalog.START and recs[0]["requires_approval"] and recs[0]["available"]
    body = {"incident_id": incident.id, "action_code": catalog.START, "container_id": lab.database.id}
    created = await api.post(f"{V1}/remediations", json=body, headers=operator_headers)
    assert created.status_code == 202 and created.json()["status"] == S.ACTION_REQUESTED
    approval_id = created.json()["approval_id"]

    assert (await api.get(f"{V1}/approvals", headers=operator_headers)).status_code == 403
    for decision, payload in (("approve", {}), ("reject", {"comment": "non merci"})):
        denied = await api.post(f"{V1}/approvals/{approval_id}/{decision}", json=payload, headers=operator_headers)
        assert denied.status_code == 403
    assert sent == []

    listed = (await api.get(f"{V1}/approvals?status=PENDING", headers=admin_headers)).json()
    assert listed["total"] == 1 and listed["items"][0]["cause"] == "DEPENDENCY_DB_DOWN"
    approved = await api.post(f"{V1}/approvals/{approval_id}/approve", json={}, headers=admin_headers)
    assert approved.status_code == 200 and sent == [created.json()["id"]]
    again = await api.post(f"{V1}/approvals/{approval_id}/approve", json={}, headers=admin_headers)
    assert again.status_code == 409 and len(sent) == 1


async def test_reject_needs_a_reason(api, make_lab, docker, sent, operator_headers, admin_headers):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    url = f"{V1}/approvals/{execution.approval.id}/reject"
    assert (await api.post(url, json={}, headers=admin_headers)).status_code == 422
    assert (await api.post(url, json={"comment": "maintenance prévue"}, headers=admin_headers)).status_code == 200
    assert (execution.status, incident.status) == (S.REJECTED, L.INVESTIGATING)
    detail = (await api.get(f"{V1}/remediations/{execution.id}", headers=operator_headers)).json()
    assert detail["status"] == S.REJECTED


async def test_only_catalogue_actions_exist(api, make_lab, admin_headers, sent):
    lab = make_lab()
    body = {"incident_id": lab.incident().id, "action_code": "rm -rf /", "container_id": lab.api.id}
    assert (await api.post(f"{V1}/remediations", json=body, headers=admin_headers)).status_code == 404
    assert (await api.post(f"{V1}/remediations", json=body)).status_code == 401
    assert sent == []


async def test_taking_over_cancels_the_pending_request(api, make_lab, docker, sent, operator_headers):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    answer = await api.patch(f"{V1}/incidents/{incident.id}", json={"status": L.INVESTIGATING}, headers=operator_headers)
    assert answer.status_code == 200 and answer.json()["status"] == L.INVESTIGATING
    assert (execution.status, execution.approval.status) == (S.CANCELLED, "CANCELLED")


async def test_nobody_changes_an_incident_during_a_remediation(api, make_lab, operator_headers):
    lab = make_lab()
    for status in (L.REMEDIATING, L.VERIFYING_RECOVERY):
        incident = lab.incident(status=status)
        for target in (L.INVESTIGATING, L.RESOLVED):
            answer = await api.patch(f"{V1}/incidents/{incident.id}", json={"status": target}, headers=operator_headers)
            assert answer.status_code == 409


async def test_taking_over_is_refused_once_the_worker_has_started(api, make_lab, docker, sent, operator_headers, clock):
    lab = make_lab("production")
    docker.states[DB_ID] = "exited"
    incident = lab.incident()
    execution = request(lab, docker, sent, incident)
    execution.status, execution.started_at = S.ACTION_APPROVED, clock.now()
    lab.db.commit()
    answer = await api.patch(f"{V1}/incidents/{incident.id}", json={"status": L.INVESTIGATING}, headers=operator_headers)
    assert answer.status_code == 409 and execution.status == S.ACTION_APPROVED

"""Lot 4.2 — règles, z-score robuste, alertes regroupées en incidents, cycle de vie (cahier §5.5, §5.6)."""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import (
    Alert,
    Application,
    ApplicationStatus,
    Container,
    Environment,
    HealthCheckResult,
    Incident,
    MetricSample,
)
from app.modules.detection import zscore
from app.modules.detection.rules import evaluate_rules
from app.modules.detection.service import detect_once
from app.modules.incidents import lifecycle
from app.modules.ml import detection_eval as replay
from app.modules.chaos import catalog

T0 = datetime(2026, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
STEP = timedelta(seconds=15)


def _sample(container_id=1, t=T0, **kw):
    base = dict(status="ok", state="running", health=None, restart_count=0, exit_code=0, oom_killed=False,
                cpu_percent=5.0, memory_percent=20.0, log_error_count=0)
    base.update(kw)
    return MetricSample(container_id=container_id, collected_at=t, **base)


def _check(container_id=1, t=T0, **kw):
    base = dict(url="http://lab/health", success=True, status_code=200, latency_ms=20.0, dependencies={"lab-db": "up"})
    base.update(kw)
    return HealthCheckResult(container_id=container_id, checked_at=t, **base)


# --- règles ------------------------------------------------------------------------


def test_stop_fires_once_on_transition():
    running, stopped = _sample(), _sample(state="exited", exit_code=137)
    hits = evaluate_rules(running, stopped)
    assert [h.code for h in hits] == ["CONTAINER_EXITED_NONZERO"]
    assert evaluate_rules(stopped, _sample(state="exited", exit_code=137)) == []


def test_clean_stop_and_oom_and_restart():
    assert [h.code for h in evaluate_rules(_sample(), _sample(state="exited", exit_code=0))] == ["CONTAINER_STOPPED"]
    codes = {h.code for h in evaluate_rules(_sample(), _sample(state="exited", exit_code=137, oom_killed=True))}
    assert codes == {"CONTAINER_EXITED_NONZERO", "OOM_KILLED"}
    assert [h.code for h in evaluate_rules(_sample(restart_count=1), _sample(restart_count=2))] == ["CONTAINER_RESTARTED"]


def test_health_check_rules():
    ok = _check()
    unreachable = _check(success=False, status_code=None, latency_ms=None, dependencies=None, error="timeout")
    db_down = _check(success=False, status_code=503, dependencies={"lab-db": "down"})
    assert [h.code for h in evaluate_rules(_sample(), _sample(), ok, unreachable)] == ["ENDPOINT_UNREACHABLE"]
    assert evaluate_rules(_sample(), _sample(), unreachable, unreachable) == []
    codes = [h.code for h in evaluate_rules(_sample(), _sample(), ok, db_down)]
    assert codes == ["HTTP_ERROR", "DEPENDENCY_DOWN"]
    assert evaluate_rules(_sample(), _sample(), db_down, db_down) == []


# --- z-score robuste ---------------------------------------------------------------


def _series(n_normal, spike, n_spike=2):
    return [5.0 + (i % 3) * 0.5 for i in range(n_normal)] + [spike] * n_spike


def test_zscore_collecting_makes_no_decision():
    assert zscore.evaluate_series("cpu_percent", _series(30, 90.0), 3, 2, 40, 240) is None


def test_zscore_fires_on_rising_edge_only():
    values = _series(100, 90.0, n_spike=2)
    hit = zscore.evaluate_series("cpu_percent", values, 3, 2, 40, 240)
    assert hit is not None and hit.zscore > 3
    assert hit.baseline_state == zscore.LEARNING
    # Une seule mesure anormale : pas encore m = 2.
    assert zscore.evaluate_series("cpu_percent", values[:-1], 3, 2, 40, 240) is None
    # Troisième mesure anormale : la condition était déjà vraie, pas de nouvelle alerte.
    assert zscore.evaluate_series("cpu_percent", values + [90.0], 3, 2, 40, 240) is None


def test_zscore_ready_after_240_samples_and_formula():
    values = _series(300, 90.0)
    hit = zscore.evaluate_series("cpu_percent", values, 3, 2, 40, 240)
    assert hit.baseline_state == zscore.READY and hit.baseline_size == 240
    # médiane 5,5 ; MAD 0,5 → z = 0,6745 × (90 − 5,5) / 0,5
    assert hit.zscore == pytest.approx(min(50.0, 0.6745 * (90 - 5.5) / 0.5))


def test_zscore_ignores_missing_values_in_window():
    values = _series(100, 90.0)
    values[-1] = None
    assert zscore.evaluate_series("cpu_percent", values, 3, 2, 40, 240) is None


def test_latency_floor_and_consecutive_slow_checks():
    def detect(values):
        return zscore.evaluate_series("latency_ms", [15.76] * 80 + values, 6, 3, 40, 240)

    assert detect([67.27] * 4) is None
    assert detect([900, 67.27, 900]) is None
    assert detect([900, None, 900, 900]) is None
    assert detect([67.27, 900, 900, 900]).window == [900] * 3
    assert detect([900] * 4) is None
    assert zscore.evaluate_series("latency_ms", [800] * 80 + [120] * 3, 6, 3, 40, 240) is None


def test_restart_grace_and_replay_keep_critical_rules():
    samples = [_sample(t=T0 + STEP * i) for i in range(60)]
    checks = [_check(t=s.collected_at) for s in samples]
    for i in range(60, 66):
        t = T0 + STEP * i
        samples.append(_sample(t=t, restart_count=1, health="starting", cpu_percent=95, memory_percent=96))
        checks.append(_check(t=t, success=i != 60, status_code=503 if i == 60 else 200,
                             dependencies={"db": "down" if i == 60 else "up"}, latency_ms=900))
    timeline = replay.Timeline({catalog.API_SERVICE: samples}, checks, [], 15)
    critical = {a.code for a in replay.rule_alerts(timeline) if a.t == samples[60].collected_at}
    assert {"HTTP_ERROR", "DEPENDENCY_DOWN", "CONTAINER_RESTARTED"} <= critical
    alerts = replay.ZScoreReplay(timeline, 40, 240).alerts(6, 3)
    # Deux points de stabilisation à 15 s, puis trois mesures anormales.
    assert len(alerts) == 3
    assert {a.code for a in alerts} == {"latency_ms", "cpu_percent", "memory_percent"}
    assert all(a.t == samples[64].collected_at for a in alerts)


# --- détection en base -------------------------------------------------------------


@pytest.fixture
def lab(db_session: Session, seeded_users):
    env = db_session.execute(select(Environment).where(Environment.name == "testing")).scalar_one()
    application = Application(
        name="recoverai-lab", compose_project="recoverai-lab", environment_id=env.id, status=ApplicationStatus.VALIDATED
    )
    db_session.add(application)
    db_session.flush()
    api = Container(docker_id="a" * 64, name="lab-api-1", image="lab-api", service_name="lab-api",
                    application_id=application.id, state="running", is_monitored=True)
    db = Container(docker_id="d" * 64, name="lab-db-1", image="postgres", service_name="lab-db",
                   application_id=application.id, state="running", is_monitored=True)
    db_session.add_all([api, db])
    db_session.commit()
    return {"api": api, "db": db}


def _collect(db_session, container, t, sample_kw=None, check_kw=None):
    db_session.add(_sample(container.id, t, **(sample_kw or {})))
    if check_kw is not None:
        db_session.add(_check(container.id, t, **check_kw))
    db_session.commit()
    return detect_once(db_session, [container])


def test_live_latency_ignores_small_and_isolated_peaks(db_session, lab):
    api = lab["api"]
    for i in range(60):
        db_session.add(_sample(api.id, T0 + STEP * i))
        db_session.add(_check(api.id, T0 + STEP * i, latency_ms=15.76))
    db_session.commit()
    for i, latency in enumerate([67.27] * 4 + [900, 15] + [900] * 5, 60):
        _collect(db_session, api, T0 + STEP * i, check_kw={"latency_ms": latency})
    alert = db_session.query(Alert).one()
    assert alert.code == "latency_ms" and alert.evidence["window"] == [900] * 3
    assert alert.detected_at.replace(tzinfo=timezone.utc) == T0 + STEP * 68
    assert db_session.query(Incident).count() == 1


def test_db_down_creates_one_incident_with_grouped_alerts(db_session: Session, lab):
    api, db = lab["api"], lab["db"]
    t = T0
    for _ in range(60):
        _collect(db_session, api, t, check_kw={})
        _collect(db_session, db, t)
        t += STEP
    assert db_session.query(Alert).count() == 0

    # La base s'arrête : règle sur lab-db + dépendance injoignable vue par lab-api.
    _collect(db_session, db, t, {"state": "exited", "exit_code": 0})
    _collect(db_session, api, t, {"log_error_count": 40},
             {"success": False, "status_code": 503, "dependencies": {"lab-db": "down"}})
    # Le z-score se déclenche à la m-ième mesure anormale consécutive.
    for _ in range(get_settings().zscore_m - 1):
        t += STEP
        _collect(db_session, db, t, {"state": "exited", "exit_code": 0})
        summary = _collect(db_session, api, t, {"log_error_count": 45},
                           {"success": False, "status_code": 503, "dependencies": {"lab-db": "down"}})

    alerts = db_session.query(Alert).order_by(Alert.id).all()
    codes = {a.code for a in alerts}
    assert {"CONTAINER_STOPPED", "HTTP_ERROR", "DEPENDENCY_DOWN", "log_error_count"} <= codes
    assert summary.alerts >= 1
    incidents = db_session.query(Incident).all()
    assert len(incidents) == 1
    incident = incidents[0]
    assert incident.status == lifecycle.DETECTED and incident.severity == "critical"
    assert {a.incident_id for a in alerts} == {incident.id}
    z_alert = next(a for a in alerts if a.detector == "zscore")
    assert z_alert.zscore > get_settings().zscore_k and z_alert.low_confidence is True
    assert z_alert.evidence["m"] == get_settings().zscore_m == 3


def test_same_sample_is_never_examined_twice(db_session: Session, lab):
    api = lab["api"]
    _collect(db_session, api, T0)
    _collect(db_session, api, T0 + STEP, {"state": "exited", "exit_code": 137})
    assert db_session.query(Alert).count() == 1
    detect_once(db_session, [api])
    assert db_session.query(Alert).count() == 1


def test_alerts_more_than_two_minutes_apart_open_new_incident(db_session: Session, lab):
    api = lab["api"]
    _collect(db_session, api, T0)
    _collect(db_session, api, T0 + STEP, {"state": "exited", "exit_code": 137})
    _collect(db_session, api, T0 + 2 * STEP, {"restart_count": 1})  # redémarre, puis…
    later = T0 + timedelta(minutes=10)
    _collect(db_session, api, later, {"restart_count": 1})
    _collect(db_session, api, later + STEP, {"state": "exited", "exit_code": 137, "restart_count": 1})
    assert db_session.query(Incident).count() == 2


# --- API ---------------------------------------------------------------------------


@pytest.fixture
def incident(db_session: Session, lab) -> Incident:
    api = lab["api"]
    _collect(db_session, api, T0)
    _collect(db_session, api, T0 + STEP, {"state": "exited", "exit_code": 137})
    return db_session.query(Incident).one()


async def test_operator_lists_alerts_and_incidents(client: AsyncClient, operator_headers, incident):
    alerts = (await client.get("/api/v1/alerts?detector=rule", headers=operator_headers)).json()
    assert alerts["total"] == 1 and alerts["items"][0]["code"] == "CONTAINER_EXITED_NONZERO"
    page = (await client.get("/api/v1/incidents?open_only=true", headers=operator_headers)).json()
    assert page["total"] == 1 and page["items"][0]["alert_count"] == 1
    detail = (await client.get(f"/api/v1/incidents/{incident.id}", headers=operator_headers)).json()
    assert [e["kind"] for e in detail["events"]] == ["created", "alert_attached"]


async def test_lifecycle_transitions_are_recorded(client: AsyncClient, operator_headers, admin_headers, incident):
    url = f"/api/v1/incidents/{incident.id}"
    r = await client.patch(url, json={"status": "INVESTIGATING", "comment": "je regarde"}, headers=operator_headers)
    assert r.status_code == 200 and r.json()["status"] == "INVESTIGATING"
    r = await client.post(f"{url}/comments", json={"comment": "base arrêtée"}, headers=operator_headers)
    assert r.status_code == 201
    r = await client.post(f"{url}/resolve", json={"comment": "base relancée"}, headers=admin_headers)
    assert r.json()["status"] == "RESOLVED" and r.json()["resolved_at"]
    r = await client.patch(url, json={"status": "REOPENED"}, headers=operator_headers)
    assert r.json()["status"] == "REOPENED" and r.json()["resolved_at"] is None
    events = r.json()["events"]
    changes = [(e["from_status"], e["to_status"]) for e in events if e["kind"] == "status_changed"]
    assert changes == [("DETECTED", "INVESTIGATING"), ("INVESTIGATING", "RESOLVED"), ("RESOLVED", "REOPENED")]
    assert all(e["user_id"] for e in events if e["kind"] in ("status_changed", "comment"))


@pytest.mark.parametrize("target", ["CLOSED", "REMEDIATING", "VERIFYING_RECOVERY", "NOPE"])
async def test_forbidden_transitions(client: AsyncClient, operator_headers, incident, target):
    r = await client.patch(f"/api/v1/incidents/{incident.id}", json={"status": target}, headers=operator_headers)
    assert r.status_code == 409


async def test_incidents_require_authentication(client: AsyncClient, incident):
    assert (await client.get("/api/v1/incidents")).status_code == 401
    assert (await client.get("/api/v1/incidents/999999", headers={})).status_code == 401


async def test_unknown_incident(client: AsyncClient, operator_headers, lab):
    assert (await client.get("/api/v1/incidents/999999", headers=operator_headers)).status_code == 404


async def test_notification_feed_and_read_receipts(client, operator_headers, admin_headers, incident, db_session):
    from app.modules.incidents.service import change_status

    url = "/api/v1/notifications"
    assert (await client.get(url)).status_code == 401
    assert (await client.post(url + "/read", json={"event_id": 1})).status_code == 401
    inbox = (await client.get(url, headers=operator_headers)).json()
    assert inbox["total"] == inbox["unread"] == 1  # pas de doublon pour l'alerte rattachée
    first = inbox["items"][0]
    assert first["incident_id"] == incident.id and first["to_status"] == "DETECTED"
    assert not first["read"]
    for target in ["AWAITING_APPROVAL", "REMEDIATING", "VERIFYING_RECOVERY", "INVESTIGATING", "RESOLVED"]:
        change_status(db_session, incident, target, None, manual=False)
    page = (await client.get(url + "?limit=2", headers=operator_headers)).json()
    assert page["total"] == page["unread"] == 4
    assert [n["to_status"] for n in page["items"]] == ["RESOLVED", "INVESTIGATING"]
    for _ in range(2):
        response = await client.post(url + "/read", json={"event_id": first["id"]}, headers=operator_headers)
        assert response.status_code == 204
    pending = (await client.get(url + "?unread_only=true&offset=2", headers=operator_headers)).json()
    assert pending["total"] == pending["unread"] == 3
    assert [n["to_status"] for n in pending["items"]] == ["AWAITING_APPROVAL"]
    change_status(db_session, incident, "REOPENED", None)
    payload = {"event_id": page["items"][0]["id"], "through": True}
    assert (await client.post(url + "/read", json=payload, headers=operator_headers)).status_code == 204
    inbox = (await client.get(url, headers=operator_headers)).json()
    assert inbox["unread"] == 1 and not inbox["items"][0]["read"]
    assert inbox["items"][0]["to_status"] == "REOPENED"
    assert all(n["read"] for n in inbox["items"][1:])
    assert (await client.get(url, headers=admin_headers)).json()["unread"] == 5


async def test_overview_links_only_containers_with_open_incident_alerts(client, operator_headers, incident, lab):
    url = "/api/v1/monitoring/overview"
    rows = (await client.get(url, headers=operator_headers)).json()
    links = {row["container_id"]: row["open_incident_ids"] for row in rows}
    assert links == {lab["api"].id: [incident.id], lab["db"].id: []}
    await client.post(f"/api/v1/incidents/{incident.id}/resolve", json={}, headers=operator_headers)
    assert all(row["open_incident_ids"] == [] for row in (await client.get(url, headers=operator_headers)).json())


def test_replacement_keeps_history_but_learns_a_fresh_baseline(db_session, lab):
    from app.modules.monitoring.router import overview

    api = lab["api"]
    for i in range(60):
        db_session.add(_sample(api.id, T0 + STEP * i, memory_percent=14.86))
        db_session.add(_check(api.id, T0 + STEP * i))
    api.instance_since = T0 + STEP * 60
    api.docker_id = "b" * 64
    db_session.commit()
    row = next(r for r in overview(None, db_session) if r.container_id == api.id)
    assert row.baseline_state == "collecting"
    assert row.latest_sample is None and row.latest_health_check is None
    for i in range(60, 64):
        _collect(db_session, api, T0 + STEP * i, {"memory_percent": 20.78}, {"latency_ms": 900})
    assert db_session.query(Alert).count() == 0
    assert db_session.query(MetricSample).count() == 64
    assert db_session.query(HealthCheckResult).filter(HealthCheckResult.current_for(api)).count() == 4
    # Les règles critiques restent actives dès la première collecte de la nouvelle instance.
    _collect(db_session, api, T0 + STEP * 64, {"state": "exited", "exit_code": 137})
    assert db_session.query(Alert).one().code == "CONTAINER_EXITED_NONZERO"


async def test_cpu_warning_then_sustained_incident(db_session, lab, client, operator_headers):
    target = lab["db"]
    for i in range(60):
        db_session.add(_sample(target.id, T0 + STEP * i, cpu_percent=0.04))
    db_session.commit()
    for i, cpu in enumerate([14.15, 18.21, 7.43, 39.99, 40, 45, 80, 91, 92, 93, 94, 95, 96], 60):
        summary = _collect(db_session, target, T0 + STEP * i, {"cpu_percent": cpu})
        assert summary.alerts == int(cpu in (80, 95))
        assert summary.incidents == int(cpu == 95)
    assert db_session.query(Incident).count() == 1
    warning, incident_alert = db_session.scalars(select(Alert).order_by(Alert.id)).all()
    assert warning.incident_id is None and warning.evidence["window"] == [40, 45, 80]
    assert incident_alert.incident_id is not None and incident_alert.observed_value == 95
    response = await client.get("/api/v1/alerts?cpu_warnings=true", headers=operator_headers)
    assert [a["id"] for a in response.json()["items"]] == [warning.id]


@pytest.mark.parametrize("break_at", [None, 80, "gap", "partial"])
def test_cpu_needs_full_minute_and_no_baseline(db_session, lab, break_at):
    samples = []
    for i in range(9):
        if i == 2 and break_at == "gap":
            continue
        data = {"cpu_percent": 90}
        if i == 2:
            if break_at == "partial":
                data["status"] = "partial"
            else:
                data["cpu_percent"] = break_at
        sample = _sample(lab["api"].id, T0 + STEP * i, **data)
        samples.append(sample)
        db_session.add(sample)
        db_session.commit()
        summary = detect_once(db_session, [lab["api"]])
        assert summary.incidents == int(i == 7)
    timeline = replay.Timeline({catalog.API_SERVICE: samples}, [], [], 15)
    assert [a.t for a in replay.rule_alerts(timeline) if a.code == "cpu_percent"] == [samples[-2].collected_at]

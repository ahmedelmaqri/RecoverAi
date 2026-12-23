"""Lot 6 — diagnostic en ligne : délai, seuil, repli humain, proposition (cahier §5.7)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.database.models import HealthCheckResult, IncidentEvent, MetricSample, RemediationExecution
from app.modules.diagnosis import service as D
from app.modules.incidents import lifecycle as L
from app.modules.ml import features as F
from app.modules.remediation import statuses as S
from app.modules.remediation.service import propose_from_diagnosis
from tests.remediation.conftest import DB_ID, HEALTH, docker, make_lab, sent  # noqa: F401 - fixtures


def model(cause="DEPENDENCY_DB_DOWN", score=0.9):
    rows = []

    def predict(row):
        rows.append(row)
        return {"cause": cause, "score": score, "uncertain": score < 0.5,
                "alternatives": [{"cause": "NORMAL", "score": 0.05}], "top_features": []}

    loaded = D.LoadedModel(predict, "test")
    return loaded, rows


@pytest.fixture
def lab(make_lab, docker):  # noqa: F811
    lab = make_lab()
    docker.states[DB_ID] = "exited"
    now = datetime.now(timezone.utc)
    for i in range(80):
        t = now - timedelta(seconds=15 * i)
        for container in (lab.api, lab.database):
            lab.db.add(MetricSample(container_id=container.id, collected_at=t, status="ok", state="running",
                                    restart_count=0, exit_code=0, oom_killed=False, cpu_percent=5.0,
                                    memory_percent=20.0, log_error_count=0))
        lab.db.add(HealthCheckResult(container_id=lab.api.id, checked_at=t, url=HEALTH, success=True, status_code=200,
                                     latency_ms=20.0, dependencies={"lab-db": "up"}))
    lab.db.commit()
    return lab


def diagnose(lab, docker, sent, loaded, now=None):  # noqa: F811
    def propose(db, incident, diagnosis):
        return propose_from_diagnosis(db, incident, diagnosis, docker, sent.append)

    return D.diagnose_pending(lab.db, propose, docker, lambda: loaded, now)


def test_waits_before_diagnosing(lab, docker, sent):  # noqa: F811
    lab.incident(ago=5)
    assert diagnose(lab, docker, sent, model()[0]) == 0


def test_sure_cause_proposes_the_action_once(lab, docker, sent):  # noqa: F811
    incident = lab.incident(ago=40)
    loaded, rows = model()
    assert diagnose(lab, docker, sent, loaded) == 1
    assert set(F.FEATURES) <= set(rows[0])
    execution = lab.db.execute(select(RemediationExecution)).scalar_one()
    assert (execution.origin, execution.action.code, execution.container_id) == (
        S.ORIGIN_POLICY, "start_container", lab.database.id)
    assert sent == [execution.id]
    diagnosis = D.latest_diagnosis(lab.db, incident.id)
    assert not diagnosis.uncertain and "score indicatif" in diagnosis.message
    assert diagnose(lab, docker, sent, loaded) == 0 and len(sent) == 1


@pytest.mark.parametrize(
    "loaded, message",
    [(model(score=0.4)[0], "incertaine"), (model(cause="NORMAL")[0], "fausse alerte"), (None, "aucun modèle")],
)
def test_without_a_sure_cause_a_human_takes_over(lab, docker, sent, loaded, message):  # noqa: F811
    incident = lab.incident(ago=40)
    assert diagnose(lab, docker, sent, loaded) == 0  # on réessaie d'abord
    incident.detected_at -= timedelta(seconds=120)
    lab.db.commit()
    assert diagnose(lab, docker, sent, loaded) == 1
    assert sent == [] and incident.status == L.INVESTIGATING
    diagnosis = D.latest_diagnosis(lab.db, incident.id)
    assert diagnosis.uncertain and message in diagnosis.message


def test_an_incident_taken_by_a_human_is_not_acted_on(lab, docker, sent):  # noqa: F811
    lab.incident(ago=40, status=L.INVESTIGATING)
    assert diagnose(lab, docker, sent, model()[0]) == 1
    assert sent == []


def test_old_incidents_are_left_alone(lab, docker, sent):  # noqa: F811
    lab.incident(ago=3600)
    assert diagnose(lab, docker, sent, model()[0]) == 0


def test_a_reopened_incident_is_diagnosed_again(lab, docker, sent):  # noqa: F811
    incident = lab.incident(ago=3600, status=L.REOPENED)
    reopened = datetime.now(timezone.utc) - timedelta(seconds=40)
    lab.db.add(IncidentEvent(incident_id=incident.id, kind="status_changed", created_at=reopened,
                             from_status=L.RESOLVED, to_status=L.REOPENED))
    lab.db.commit()
    assert diagnose(lab, docker, sent, model()[0]) == 1 and len(sent) == 1


def test_waits_for_a_clean_window_after_a_remediation(lab, docker, sent, make_lab):  # noqa: F811
    first = lab.incident(ago=40)
    diagnose(lab, docker, sent, model()[0])
    execution = lab.db.execute(select(RemediationExecution)).scalar_one()
    now = datetime.now(timezone.utc)
    execution.status, execution.executed_at, execution.finished_at = S.SERVICE_RECOVERED, now, now
    first.status = L.RESOLVED
    lab.incident(ago=40)
    lab.db.commit()
    assert diagnose(lab, docker, sent, model()[0]) == 0
    execution.finished_at = now - timedelta(seconds=121)
    lab.db.commit()
    assert diagnose(lab, docker, sent, model()[0]) == 1


def test_missing_or_corrupt_model_file(tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "diagnosis_model_path", str(tmp_path / "absent.joblib"))
    assert D.load_model() is None
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"pas un modele")
    monkeypatch.setattr(get_settings(), "diagnosis_model_path", str(bad))
    assert D.load_model() is None

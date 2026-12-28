"""Aperçu ML et export authentifié sur un laboratoire isolé."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from io import StringIO

import joblib
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import AuditLog, Incident, MetricSample, RemediationExecution
from app.database.seeds import seed_remediation_actions
from app.modules.chaos import catalog, service
from app.modules.ml import dataset, detection_eval, features as F
from app.modules.ml.diagnosis import train_random_forest
from tests.chaos.test_chaos import lab  # noqa: F401

URL = "/api/v1/ml"
T0 = datetime(2026, 12, 15, 10, tzinfo=timezone.utc)


async def test_ml_access(client, operator_headers):
    for path in ("/model", "/dataset", "/dataset.csv"):
        assert (await client.get(URL + path)).status_code == 401
    assert (await client.get(URL + "/dataset.csv", headers=operator_headers)).status_code == 403


async def test_missing_and_invalid_model_never_report_a_score(client, operator_headers, tmp_path, monkeypatch):
    path = tmp_path / "missing.joblib"
    monkeypatch.setattr(get_settings(), "diagnosis_model_path", str(path))
    path.with_suffix(".json").write_text('{"test_macro_f1": 1}')
    result = (await client.get(URL + "/model", headers=operator_headers)).json()
    assert result == {"status": "missing", "version": None, "info": None}
    path.write_bytes(b"invalide")
    result = (await client.get(URL + "/model", headers=operator_headers)).json()
    assert result["status"] == "unreadable" and result["info"] is None


async def test_model_reads_real_parameters_and_rejects_inconsistent_card(client, admin_headers, tmp_path, monkeypatch):
    path = tmp_path / "test.joblib"
    monkeypatch.setattr(get_settings(), "diagnosis_model_path", str(path))
    rows = [{**dict.fromkeys(F.FEATURES, i), "label": label} for i, label in enumerate(catalog.ALL_LABELS)]
    model = train_random_forest(rows, 17)
    joblib.dump(model, path)
    card = path.with_suffix(".json")
    metadata = {"type": "RandomForestClassifier", "params": model.get_params(), "features": F.FEATURES,
                "classes": list(model.classes_), "dataset": "train.csv", "test_macro_f1": 0.82}
    card.write_text(json.dumps(metadata))
    result = (await client.get(URL + "/model", headers=admin_headers)).json()
    info = result["info"]
    assert result["status"] == "loaded" and info["classes"] == list(model.classes_)
    assert info["trees"] == 300 and info["seed"] == 17 and info["features"] == F.FEATURES
    assert info["card_compatible"] and info["test_macro_f1"] == 0.82
    card.write_text(json.dumps({**metadata, "features": list(reversed(F.FEATURES))}))
    info = (await client.get(URL + "/model", headers=admin_headers)).json()["info"]
    assert not info["card_compatible"] and info["test_macro_f1"] is None


async def test_absent_lab_returns_empty_overview_and_no_download(client, admin_headers):
    result = (await client.get(URL + "/dataset", headers=admin_headers)).json()
    assert result["message"] and result["rows"] == 0 and result["last_window"] is None
    assert not any(result["meets_minimums"].values())
    assert (await client.get(URL + "/dataset.csv", headers=admin_headers)).status_code == 409


def samples(db, container, count=60):
    db.add_all(MetricSample(container_id=container.id, collected_at=T0 + timedelta(seconds=i * 15),
                            status="ok", state="running", cpu_percent=3, memory_percent=20)
               for i in range(count))
    db.commit()


async def test_normal_measurements_before_first_injection(client, operator_headers, db_session, lab):
    samples(db_session, lab["shop"])
    assert (await client.get(URL + "/dataset", headers=operator_headers)).json()["rows"] == 0
    samples(db_session, lab["api"], 20)
    data = (await client.get(URL + "/dataset", headers=operator_headers)).json()
    assert data["rows"] == data["rows_per_label"]["NORMAL"] == 17
    assert data["normal_seconds"] == 17 * 15
    assert sum(data["faults_per_label"].values()) == 0


async def test_summary_matches_export_without_leaking_other_services(client, admin_headers, operator_headers, db_session, lab):
    samples(db_session, lab["api"])
    samples(db_session, lab["db"])
    for status, minute, repair in [("completed", 2, False), ("failed", 6, False), ("completed", 9, True),
                                    ("completed", 60, False), ("running", 70, False)]:
        run = service.create_run(db_session, "api_crash", seed=1, wait_remediation=repair)
        run.status = status
        run.fault_started_at = T0 + timedelta(minutes=minute)
        if status != "running":
            run.fault_ended_at = run.fault_started_at + timedelta(seconds=90)
        db_session.commit()
    summary = (await client.get(URL + "/dataset", headers=operator_headers)).json()
    assert summary["faults_per_label"]["CONTAINER_CRASH"] == 1
    assert summary["excluded_runs"] == {"failed": 1, "unfinished": 1, "remediation": 1, "no_window": 1}
    result = await client.get(URL + "/dataset.csv", headers={**admin_headers, "Origin": "http://localhost:5173"})
    assert result.status_code == 200 and "attachment" in result.headers["content-disposition"]
    assert "Content-Disposition" in result.headers["access-control-expose-headers"]
    assert "no-store" in result.headers["cache-control"]
    reader = csv.DictReader(StringIO(result.text))
    assert reader.fieldnames == F.COLUMNS
    rows = list(reader)
    assert len(rows) == summary["rows"]
    assert Counter(r["label"] for r in rows) == Counter(summary["rows_per_label"])
    assert len(set(r["group"] for r in rows)) == sum(summary["split_preview"].values())
    entry = db_session.scalar(select(AuditLog).where(AuditLog.action == "dataset.exported"))
    assert entry.details["rows"] == len(rows) and entry.user_id is not None
    assert entry.details["filename"] in result.headers["content-disposition"]
    assert summary["min_faults_per_class"] == dataset.MIN_FAULTS_PER_CLASS


@pytest.mark.parametrize("action", ["start_container", "restart_container"])
async def test_intervention_cuts_labels_in_preview_csv_and_replay(
    client, admin_headers, db_session, lab, tmp_path, action,
):
    db = db_session
    samples(db, lab["api"])
    samples(db, lab["db"])
    run = service.create_run(db, "db_down", seed=3)
    start = T0 + timedelta(minutes=2)
    run.status = "completed"
    run.fault_started_at = start
    run.fault_ended_at = start + timedelta(seconds=150)
    run.recovered_at = start + timedelta(seconds=160)
    incident = Incident(application_id=lab["db"].application_id, title="Base indisponible",
                        status="RESOLVED", severity="critical", detected_at=start, last_alert_at=start)
    db.add(incident)
    actions = seed_remediation_actions(db)

    def intervention(container, code, offset):
        t = start + timedelta(seconds=offset) if offset is not None else None
        db.add(RemediationExecution(
            incident=incident, container=lab[container], action=actions[code], origin="policy",
            status="SERVICE_RECOVERED" if t else "CANCELLED", risk_level="low",
            requested_at=t or start, executed_at=t, recovered_at=t + timedelta(seconds=20) if t else None,
        ))

    intervention("db", action, -60)
    intervention("api", action, 10)
    intervention("db", "run_health_check", 15)
    intervention("db", action, None)
    intervention("db", action, 90)
    intervention("db", action, 60)
    db.commit()
    preview = (await client.get(URL + "/dataset", headers=admin_headers)).json()
    download = await client.get(URL + "/dataset.csv", headers=admin_headers)
    rows = list(csv.DictReader(StringIO(download.text)))
    assert preview["rows"] == len(rows)
    assert preview["rows_per_label"][run.label] == 2
    assert preview["faults_per_label"][run.label] == 1
    assert [datetime.fromisoformat(r["window_end"]) - start for r in rows if r["run_id"]] == [
        timedelta(seconds=30), timedelta(seconds=45)
    ]
    # À partir de l'intervention, aucune fenêtre de transition ne devient normale.
    assert not any(start + timedelta(seconds=60) <= datetime.fromisoformat(r["window_end"])
                   < start + timedelta(seconds=160) + F.SETTLE + F.WINDOW for r in rows)
    path = tmp_path / "export.csv"
    dataset.export(db, path)
    assert list(csv.DictReader(StringIO(path.read_text()))) == rows
    timeline = detection_eval.load_timeline(
        *(dataset.sibling(path, f".{kind}.csv") for kind in ("samples", "checks", "faults")), 15
    )
    fault, = timeline.faults
    assert fault.end == start + timedelta(seconds=150)
    assert fault.intervention_at == start + timedelta(seconds=60)
    assert fault.blocked_until == start + timedelta(seconds=160) + F.SETTLE
    assert fault.effective_end == start + timedelta(seconds=80)
    late = detection_eval.TimedAlert(start + timedelta(seconds=145), "lab-db", "CONTAINER_STOPPED")
    metrics = detection_eval.evaluate([late], timeline, {f"run-{run.id}": "test"}, {"test"})
    assert (metrics.tp, metrics.fn, metrics.fp) == (0, 1, 1)

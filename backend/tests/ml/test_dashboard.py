"""Aperçu ML et export authentifié sur un laboratoire isolé."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from io import StringIO

import joblib
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import AuditLog, MetricSample
from app.modules.chaos import catalog, service
from app.modules.ml import dataset, features as F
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

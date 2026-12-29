"""Lot 7 — données de l'interface : résultats mesurés, historique borné, baseline, auteurs."""
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import get_settings
from app.database.models import IncidentEvent, MetricSample
from tests.remediation.conftest import docker, make_lab  # noqa: F401 - fixtures

V1 = "/api/v1"


async def test_results_are_empty_without_files(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path / "absent"))
    assert (await client.get(f"{V1}/ml/results")).status_code == 401
    answer = await client.get(f"{V1}/ml/results", headers=operator_headers)
    assert answer.status_code == 200 and answer.json() == {"evaluation": None, "recovery": None, "baseline_b0": None}


async def test_results_come_from_the_files(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    (tmp_path / "jeu").mkdir()
    (tmp_path / "jeu" / "results.json").write_text(json.dumps({"detection": {"h1_met": False}}))
    (tmp_path / "mttr_a.json").write_text(json.dumps({"summary": {"TOTAL": {"faults": 10}}}))
    (tmp_path / "mttr_casse.json").write_text("{")
    body = (await client.get(f"{V1}/ml/results", headers=operator_headers)).json()
    assert body["evaluation"]["detection"]["h1_met"] is False
    assert body["recovery"]["summary"]["TOTAL"]["faults"] == 10
    assert body["baseline_b0"] is None


async def test_h1_corrects_legacy_verdict_without_changing_the_file(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    path = tmp_path / "jeu" / "results.json"
    path.parent.mkdir()
    original = {"detection": {
        "h1_met": True,
        "recoverai": {"tp": 9, "fn": 1, "fp": 1},
        "b1_fixed_thresholds": {"tp": 8, "fn": 2, "fp": 1},
    }}
    path.write_text(json.dumps(original))
    body = (await client.get(f"{V1}/ml/results", headers=operator_headers)).json()
    assert body["evaluation"]["detection"]["h1_met"] is False
    assert json.loads(path.read_text()) == original


async def test_an_unfinished_b0_campaign_is_not_shown(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    file = tmp_path / "b0_h3.json"
    for complete in (False, True):
        file.write_text(json.dumps({"complete": complete, "seed": 67, "summary": {}}))
        body = (await client.get(f"{V1}/ml/results", headers=operator_headers)).json()
        assert (body["baseline_b0"] is not None) is complete


def campaign():
    return {
        "complete": True,
        "window_seconds": 300,
        "summary": {"TOTAL": {"faults": 2}, "DEPENDENCY_DB_DOWN": {"faults": 1}, "CPU_SATURATION": {"faults": 1}},
        "faults": [
            {"scenario": "db_down", "label": "DEPENDENCY_DB_DOWN", "seed": 0, "parameters": {}},
            {"scenario": "api_cpu_burn", "label": "CPU_SATURATION", "seed": 39, "parameters": {"workers": 2}},
        ],
    }


@pytest.mark.parametrize("difference", [
    "incomplete", "partial_recovery", "seed", "order", "parameters", "window", "missing", "totals", "legacy",
])
async def test_h3_excludes_incompatible_campaigns(client, operator_headers, tmp_path, monkeypatch, difference):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    recovery = campaign()
    b0 = dict(campaign(), complete=True, seed=67)
    if difference == "incomplete":
        b0["complete"] = False
    elif difference == "partial_recovery":
        recovery["complete"] = False
    elif difference == "totals":
        b0["summary"]["TOTAL"]["faults"] = 3
    elif difference == "seed":
        b0["faults"][0]["seed"] = 12
    elif difference == "order":
        b0["faults"].reverse()
    elif difference == "parameters":
        b0["faults"][1]["parameters"]["workers"] = 3
    elif difference == "window":
        b0["window_seconds"] = 60
    elif difference == "missing":
        b0["faults"].pop()
    else:
        del recovery["faults"][0]["seed"]
    (tmp_path / "mttr.json").write_text(json.dumps(recovery))
    (tmp_path / "b0_h3.json").write_text(json.dumps(b0))
    body = (await client.get(f"{V1}/ml/results", headers=operator_headers)).json()
    assert body["recovery"] == recovery and body["baseline_b0"] is None


async def test_h3_uses_latest_matching_baseline_and_ignores_extra_db_crash(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    (tmp_path / "mttr.json").write_text(json.dumps(campaign()))
    match = dict(campaign(), complete=True, seed=67)
    match["faults"].append({"scenario": "db_crash", "label": "DEPENDENCY_DB_CRASH", "seed": None})
    older = tmp_path / "b0_match.json"
    older.write_text(json.dumps(match))
    os.utime(older, (1, 1))
    unrelated = dict(campaign(), complete=True, seed=68)
    unrelated["faults"][1]["seed"] = 123
    (tmp_path / "b0_latest.json").write_text(json.dumps(unrelated))
    body = (await client.get(f"{V1}/ml/results", headers=operator_headers)).json()
    assert body["baseline_b0"] == match


async def test_overview_gives_the_baseline_and_metrics_accept_an_end(client, operator_headers, make_lab):  # noqa: F811
    lab = make_lab()
    now = datetime.now(timezone.utc)
    for i in range(60):
        lab.db.add(MetricSample(container_id=lab.api.id, collected_at=now - timedelta(seconds=15 * i), status="ok"))
    lab.db.commit()
    rows = {r["container_id"]: r for r in (await client.get(f"{V1}/monitoring/overview", headers=operator_headers)).json()}
    assert rows[lab.api.id]["baseline_state"] == "learning"
    assert rows[lab.database.id]["baseline_state"] == "collecting"
    end = (now - timedelta(minutes=5)).isoformat()
    answer = await client.get(
        f"{V1}/monitoring/containers/{lab.api.id}/metrics", params={"minutes": 2, "until": end}, headers=operator_headers
    )
    assert len(answer.json()["samples"]) == 9


async def test_events_name_their_author(client, operator_headers, seeded_users, make_lab):  # noqa: F811
    lab = make_lab()
    incident = lab.incident()
    lab.db.add(IncidentEvent(incident_id=incident.id, kind="comment", created_at=incident.detected_at, comment="ok",
                             user_id=seeded_users["operator"].id))
    lab.db.commit()
    events = (await client.get(f"{V1}/incidents/{incident.id}", headers=operator_headers)).json()["events"]
    assert events[-1]["user_name"] == "Bob Operator"


async def test_diagnostic_only_fallback(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    folder = tmp_path / "jeu"
    folder.mkdir()
    path = folder / "diagnostic.json"
    path.write_text('{"train": 2, "test": 1, "rules": {}}')

    async def evaluation():
        answer = await client.get(f"{V1}/ml/results", headers=operator_headers)
        assert answer.status_code == 200
        return answer.json()["evaluation"]

    assert await evaluation() is None
    score = {
        "labels": ["CPU"], "confusion_matrix": [[1]], "per_class": {"CPU": {"f1": 1}},
        "macro_f1": 1, "accuracy": 1, "per_fault": {"correct": 1, "faults": 1},
    }
    path.write_text(json.dumps({"train": 2, "test": 1, "random_forest": score, "rules": score, "groups": {}}))
    result = await evaluation()
    assert result["detection"] is None and "groups" not in result
    assert result["diagnosis"]["h2_met"]
    assert result["diagnosis"]["b1_rules_per_fault"] == score["per_fault"]
    (folder / "results.json").write_text(json.dumps({"detection": {"h1_met": False}}))
    assert (await evaluation())["detection"] == {"h1_met": False}

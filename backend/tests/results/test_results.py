"""Lot 7 — données de l'interface : résultats mesurés, historique borné, baseline, auteurs."""
import json
from datetime import datetime, timedelta, timezone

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


async def test_an_unfinished_b0_campaign_is_not_shown(client, operator_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "results_dir", str(tmp_path))
    file = tmp_path / "b0_h3.json"
    for complete in (False, True):
        file.write_text(json.dumps({"complete": complete, "seed": 67, "summary": {}}))
        body = (await client.get(f"{V1}/ml/results", headers=operator_headers)).json()
        assert (body["baseline_b0"] is not None) is complete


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

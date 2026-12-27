"""Lot 5.2 — découpage sans fuite, diagnostic, détection par événement et script d'évaluation (cahier §7)."""
import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.modules.chaos import catalog
from app.modules.ml import detection_eval as D
from app.modules.ml import diagnosis
from app.modules.ml import evaluate as E
from app.modules.ml import features as F
from app.modules.ml import split as S
from app.modules.ml.dataset import CHECK_COLUMNS, FAULT_COLUMNS, SAMPLE_COLUMNS, sibling, summarize

T0 = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc)
STEP = timedelta(seconds=15)


def test_minimums_count_distinct_exported_faults_and_unrounded_duration(monkeypatch):
    monkeypatch.setattr(get_settings(), "collection_interval_seconds", 15)
    runs = [
        SimpleNamespace(id=100 * i + j, label=label, status="completed", parameters={}, campaign="test", seed=j)
        for i, label in enumerate(catalog.FAULT_LABELS, 1) for j in range(15)
    ]
    rows = [{"label": catalog.NORMAL, "run_id": None}] * 1439
    meta = summarize(rows, runs)
    assert meta["meets_minimums"] == {"faults_per_class": False, "normal_hours": False}
    assert sum(meta["faults_per_label"].values()) == 0
    rows.append(rows[0])
    rows.extend({"label": r.label, "run_id": r.id} for r in runs)
    rows.append(rows[-1])
    meta = summarize(rows, runs)
    assert meta["meets_minimums"] == {"faults_per_class": True, "normal_hours": True}
    assert set(meta["faults_per_label"].values()) == {15}
    runs[-1].parameters = {"wait_remediation": True}
    runs[0].status = "failed"
    assert sum(summarize(rows, runs)["faults_per_label"].values()) == 73


@pytest.mark.parametrize("tp,fp,expected", [(9, 1, True), (9, 2, False), (9, 3, False), (3, 1, False)])
def test_h1_requires_both_a_higher_f1_and_fewer_false_alerts(tp, fp, expected):
    base = D.DetectionMetrics(tp=6, fn=4, fp=2)
    ours = D.DetectionMetrics(tp=tp, fn=10 - tp, fp=fp)
    assert D.h1_met(ours, base) is expected


def test_h1_uses_unrounded_f1():
    ours = D.DetectionMetrics(tp=100000, fp=1)
    base = D.DetectionMetrics(tp=100000, fp=2)
    assert ours.as_dict()["f1"] == base.as_dict()["f1"]
    assert D.h1_met(ours, base)


# --- découpage ---------------------------------------------------------------------


def test_split_is_by_group_stratified_and_reproducible():
    groups = {f"run-{i}": catalog.FAULT_LABELS[i % 5] for i in range(75)}
    groups |= {f"normal-{i}": catalog.NORMAL for i in range(40)}
    first = S.split_groups(groups, seed=42)
    assert first == S.split_groups(groups, seed=42)
    for label in catalog.ALL_LABELS:
        members = [g for g, l in groups.items() if l == label]
        test = [g for g in members if first[g] == S.TEST]
        assert len(test) == round(len(members) * 0.3)
        assert any(first[g] == S.VALIDATION for g in members)


def test_frozen_split_is_reused_and_new_groups_never_go_to_test(tmp_path: Path):
    path = tmp_path / "d.split.json"
    groups = {f"run-{i}": catalog.CONTAINER_CRASH for i in range(10)}
    first, created = S.load_or_create(path, groups, seed=1)
    assert created
    again, created = S.load_or_create(path, groups | {"run-99": catalog.CONTAINER_CRASH}, seed=999)
    assert not created
    assert {g: again[g] for g in first} == first
    assert again["run-99"] == S.TRAIN


# --- baseline de diagnostic --------------------------------------------------------


@pytest.mark.parametrize(
    "row,expected",
    [
        ({"api_running_ratio": "0.5", "api_exit_nonzero": "1"}, catalog.CONTAINER_CRASH),
        ({"api_running_ratio": "0.5", "api_exit_nonzero": "1", "api_oom_killed": "1"}, catalog.MEMORY_EXHAUSTION),
        ({"api_running_ratio": "1", "db_running_ratio": "0.5"}, catalog.DEPENDENCY_DB_DOWN),
        ({"api_running_ratio": "1", "api_mem_pct_max": "95"}, catalog.MEMORY_EXHAUSTION),
        ({"api_running_ratio": "1", "api_cpu_max": "49"}, catalog.CPU_SATURATION),
        ({"api_running_ratio": "1", "api_log_error": "200"}, catalog.APP_ERROR_5XX),
        ({"api_running_ratio": "1", "api_cpu_max": "", "api_log_error": "0"}, catalog.NORMAL),
    ],
)
def test_rule_based_diagnosis(row, expected):
    assert diagnosis.rule_based(row) == expected


# --- jeu synthétique réaliste ------------------------------------------------------


def _fault_effect(label: str, progress: float) -> tuple[dict, dict, dict]:
    """Effet d'une panne sur (lab-api, health check, lab-db) à `progress` ∈ [0, 1]."""
    api, check, db = {}, {}, {}
    if label == catalog.CONTAINER_CRASH:
        api = {"state": "exited", "exit_code": 137, "cpu_percent": None, "memory_percent": None}
        check = {"success": False, "status_code": None, "latency_ms": None, "dependencies": None}
    elif label == catalog.MEMORY_EXHAUSTION:
        api = {"memory_percent": 15 + 80 * progress}
    elif label == catalog.CPU_SATURATION:
        api = {"cpu_percent": 49.0}
        check = {"latency_ms": 400.0}
    elif label == catalog.DEPENDENCY_DB_DOWN:
        db = {"state": "exited", "exit_code": 0, "cpu_percent": None, "memory_percent": None}
        api = {"log_error_count": 6, "log_connection_refused_count": 6}
        check = {"success": False, "status_code": 503, "dependencies": {"lab-db": "down"}}
    elif label == catalog.APP_ERROR_5XX:
        api = {"log_error_count": 50, "log_exception_count": 50}
    return api, check, db


def _write(path: Path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def make_dataset(tmp_path: Path, per_class: int = 4) -> Path:
    rng = random.Random(7)
    labels = [label for label in catalog.FAULT_LABELS for _ in range(per_class)]
    rng.shuffle(labels)
    t = T0
    end_of_baseline = T0 + timedelta(minutes=40)
    plan, cursor = [], end_of_baseline
    for run_id, label in enumerate(labels, start=1):
        duration = timedelta(seconds=rng.randint(90, 150))
        plan.append((run_id, label, cursor, cursor + duration))
        cursor += duration + timedelta(minutes=8)
    stop = cursor

    api_rows, db_rows, check_rows = [], [], []
    api_s, db_s, checks = [], [], []
    while t < stop:
        active = next(((r, l, s, e) for r, l, s, e in plan if s <= t < e), None)
        api = {"status": "ok", "state": "running", "health": None, "restart_count": 0, "exit_code": 0,
               "oom_killed": False, "cpu_percent": 3 + rng.random() * 3, "memory_percent": 15 + rng.random(),
               "log_error_count": 0, "log_exception_count": 0, "log_connection_refused_count": 0, "log_timeout_count": 0}
        db = dict(api, cpu_percent=1 + rng.random(), memory_percent=10 + rng.random())
        check = {"url": "http://lab/health", "success": True, "status_code": 200,
                 "latency_ms": 20 + rng.random() * 10, "dependencies": {"lab-db": "up"}, "error": None}
        if active:
            run_id, label, start, end = active
            a, c, d = _fault_effect(label, (t - start) / (end - start))
            api.update(a), check.update(c), db.update(d)
        api_rows.append({"container": "lab-api", "t": t.isoformat(), **api})
        db_rows.append({"container": "lab-db", "t": t.isoformat(), **db})
        check_rows.append({"t": t.isoformat(), **check, "dependencies": json.dumps(check["dependencies"]) if check["dependencies"] else ""})
        sample_fields = {k: api[k] for k in ("state", "restart_count", "exit_code", "oom_killed")}
        api_s.append(F.Sample(t=t, status="ok", cpu=api["cpu_percent"], mem_pct=api["memory_percent"],
                              log_error=api["log_error_count"], log_exception=api["log_exception_count"],
                              log_connection_refused=api["log_connection_refused_count"], log_timeout=0, **sample_fields))
        db_s.append(F.Sample(t=t, status="ok", state=db["state"], exit_code=db["exit_code"], cpu=db["cpu_percent"],
                             mem_pct=db["memory_percent"]))
        checks.append(F.Check(t=t, success=check["success"], status_code=check["status_code"],
                              latency_ms=check["latency_ms"],
                              dependency_down=bool(check["dependencies"]) and check["dependencies"].get("lab-db") != "up"))
        t += STEP

    faults = [F.Fault(r, l, l.lower(), s, e, e + timedelta(seconds=5), True) for r, l, s, e in plan]
    csv_path = tmp_path / "dataset.csv"
    _write(csv_path, F.COLUMNS, F.build_rows(api_s, db_s, checks, faults))
    _write(sibling(csv_path, ".samples.csv"), SAMPLE_COLUMNS, api_rows + db_rows)
    _write(sibling(csv_path, ".checks.csv"), CHECK_COLUMNS, check_rows)
    _write(
        sibling(csv_path, ".faults.csv"),
        FAULT_COLUMNS,
        [{"run_id": f.run_id, "label": f.label, "scenario_code": f.scenario_code, "start": f.start.isoformat(),
          "end": f.end.isoformat(), "recovered": f.recovered.isoformat(), "completed": True, "seed": 1, "campaign": "t"}
         for f in faults],
    )
    return csv_path


# --- détection par événement -------------------------------------------------------


def test_event_metrics_definitions(tmp_path: Path):
    path = make_dataset(tmp_path, per_class=1)
    timeline = D.load_timeline(sibling(path, ".samples.csv"), sibling(path, ".checks.csv"), sibling(path, ".faults.csv"), 15)
    split = {f"run-{f.run_id}": S.TEST for f in timeline.faults}
    first, second = timeline.faults[0], timeline.faults[1]
    alerts = [
        D.TimedAlert(first.start + timedelta(seconds=30), "lab-api", "x"),   # VP (délai 30 s)
        D.TimedAlert(first.end + timedelta(seconds=50), "lab-api", "x"),     # dans la marge de 60 s : pas un FP
        D.TimedAlert(first.end + timedelta(seconds=90), "lab-api", "x"),     # après la marge : FP
    ]
    metrics = D.evaluate(alerts, timeline, split, {S.TEST})
    assert metrics.tp == 1 and metrics.fp == 1
    assert metrics.fn == len(timeline.faults) - 1 and second.run_id in metrics.missed
    assert metrics.mttd_seconds == pytest.approx(30)


def test_replayed_detectors_find_faults(tmp_path: Path):
    path = make_dataset(tmp_path, per_class=1)
    timeline = D.load_timeline(sibling(path, ".samples.csv"), sibling(path, ".checks.csv"), sibling(path, ".faults.csv"), 15)
    split = {f"run-{f.run_id}": S.TEST for f in timeline.faults}
    rules = D.rule_alerts(timeline)
    assert {a.code for a in rules} >= {"CONTAINER_EXITED_NONZERO", "ENDPOINT_UNREACHABLE", "DEPENDENCY_DOWN"}
    replay = D.ZScoreReplay(timeline, 40, 240)
    ours = D.evaluate(rules + replay.alerts(3.0, 2), timeline, split, {S.TEST})
    fixed = D.evaluate(D.fixed_threshold_alerts(timeline), timeline, split, {S.TEST})
    assert ours.recall == 1.0
    # Les seuils fixes ne voient ni le CPU bridé à 50 % ni les erreurs 5xx (HTTP 200).
    assert fixed.recall < 1.0


# --- script complet ----------------------------------------------------------------


def test_evaluate_end_to_end(tmp_path: Path):
    path = make_dataset(tmp_path, per_class=4)
    out = tmp_path / "results"
    results = E.run(path, out, seed=3)
    for name in ("results.json", "results.md", "confusion_random_forest.png", "confusion_rules.png",
                 "detection.png", "feature_importance.png", "random_forest.joblib", "random_forest.json"):
        assert (out / name).exists(), name
    assert results["split"]["created_now"] is True
    assert results["diagnosis"]["test_windows"] > 0
    assert 0 <= results["diagnosis"]["random_forest"]["macro_f1"] <= 1
    assert results["detection"]["tuned"]["k"] in D.K_GRID
    # Aucune fenêtre de test n'appartient à une panne de l'entraînement.
    frozen = json.loads(sibling(path, ".split.json").read_text(encoding="utf-8"))["groups"]
    assert results["split"]["groups"][S.TEST] == sum(1 for v in frozen.values() if v == S.TEST)
    # Deuxième exécution : même découpage figé, mêmes résultats de diagnostic.
    again = E.run(path, out, seed=999)
    assert again["split"]["created_now"] is False
    assert again["diagnosis"]["random_forest"]["macro_f1"] == results["diagnosis"]["random_forest"]["macro_f1"]

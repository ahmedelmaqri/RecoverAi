"""Lot 4.1 — caractéristiques et étiquetage du jeu de données (cahier §5.5, §5.7, §7.4)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.modules.ml import features as F

T0 = datetime(2026, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
STEP = timedelta(seconds=15)


def _normal(t, cpu=5.0, mem=20.0):
    return F.Sample(t=t, status="ok", state="running", restart_count=0, exit_code=0, oom_killed=False,
                    cpu=cpu, mem_pct=mem, log_error=0, log_exception=0, log_connection_refused=0, log_timeout=0)


def _timeline(minutes=60, crash_at=40, crash_minutes=3):
    """lab-api normal, puis arrêté (exit 137) pendant `crash_minutes`, puis de nouveau normal."""
    api, db, checks = [], [], []
    crash_start = T0 + timedelta(minutes=crash_at)
    crash_end = crash_start + timedelta(minutes=crash_minutes)
    t = T0
    while t < T0 + timedelta(minutes=minutes):
        cpu = 5.0 + (hash(t) % 3)
        if crash_start <= t < crash_end:
            api.append(F.Sample(t=t, status="ok", state="exited", restart_count=0, exit_code=137, oom_killed=False,
                                log_error=0, log_exception=0, log_connection_refused=0, log_timeout=0))
            checks.append(F.Check(t=t, success=False))
        else:
            api.append(_normal(t, cpu=cpu))
            checks.append(F.Check(t=t, success=True, status_code=200, latency_ms=20.0))
        db.append(_normal(t, cpu=1.0, mem=10.0))
        t += STEP
    fault = F.Fault(run_id=1, label="CONTAINER_CRASH", scenario_code="api_crash", start=crash_start,
                    end=crash_end, recovered=crash_end + timedelta(seconds=20), completed=True)
    return api, db, checks, fault


def test_robust_z_matches_cahier_formula():
    baseline = [10.0] * 10 + [12.0] * 10 + [11.0] * 5
    # médiane 11, MAD 1 → z = 0,6745 × (15 − 11) / 1
    assert F.robust_z(15.0, baseline, mad_floor=0.1) == pytest.approx(0.6745 * 4)


def test_robust_z_needs_enough_history_and_is_clipped():
    assert F.robust_z(5.0, [1.0] * 5, mad_floor=0.5) is None
    assert F.robust_z(1e6, [1.0] * 30, mad_floor=0.5) == F.Z_CLIP


def test_rows_are_labelled_from_fault_times_only():
    api, db, checks, fault = _timeline()
    rows = F.build_rows(api, db, checks, [fault])
    labels = {r["label"] for r in rows}
    assert labels == {"NORMAL", "CONTAINER_CRASH"}

    crash_rows = [r for r in rows if r["label"] == "CONTAINER_CRASH"]
    for row in crash_rows:
        t = datetime.fromisoformat(row["window_end"])
        assert fault.start + F.ONSET <= t <= fault.end
        assert row["group"] == "run-1" and row["run_id"] == 1
        assert row["api_exit_nonzero"] == 1.0
        assert row["api_running_ratio"] < 1.0
        assert row["hc_fail_ratio"] > 0


def test_transition_windows_are_dropped():
    api, db, checks, fault = _timeline()
    rows = F.build_rows(api, db, checks, [fault])
    for row in rows:
        if row["label"] != "NORMAL":
            continue
        t = datetime.fromisoformat(row["window_end"])
        window_start = t - F.WINDOW
        # Une fenêtre NORMAL ne touche ni la panne ni les 2 min qui suivent le rétablissement.
        assert not (window_start < fault.blocked_until and t > fault.start)


def test_normal_rows_have_z_scores_once_baseline_is_ready():
    api, db, checks, fault = _timeline()
    rows = F.build_rows(api, db, checks, [fault])
    early = [r for r in rows if datetime.fromisoformat(r["window_end"]) < T0 + timedelta(minutes=5)]
    late = [r for r in rows if r["label"] == "NORMAL" and datetime.fromisoformat(r["window_end"]) > T0 + timedelta(minutes=33)]
    assert all(r["z_api_cpu"] is None for r in early)
    assert late and all(r["z_api_cpu"] is not None and abs(r["z_api_cpu"]) < 5 for r in late)


def test_failed_run_is_never_labelled_and_blocks_normal():
    api, db, checks, fault = _timeline()
    failed = F.Fault(**{**fault.__dict__, "completed": False})
    rows = F.build_rows(api, db, checks, [failed])
    assert {r["label"] for r in rows} == {"NORMAL"}
    assert all(not (datetime.fromisoformat(r["window_end"]) - F.WINDOW < failed.blocked_until
                    and datetime.fromisoformat(r["window_end"]) > failed.start) for r in rows)


def test_memory_slope_and_cpu_spike():
    api = [_normal(T0 + i * STEP, cpu=5.0, mem=20.0) for i in range(160)]
    t_start = T0 + 160 * STEP
    leak = [_normal(t_start + i * STEP, cpu=40.0, mem=20.0 + 5 * i) for i in range(8)]
    window = F.window_features(leak, [], [])
    assert window["api_mem_slope_pct_per_min"] == pytest.approx(20.0)
    rows = F.build_rows(api + leak, [], [], [])
    assert rows[-1]["z_api_cpu"] == F.Z_CLIP or rows[-1]["z_api_cpu"] > 10


def test_columns_are_stable():
    assert F.COLUMNS[:5] == ["window_end", "label", "group", "run_id", "scenario_code"]
    assert len(F.FEATURES) == len(set(F.FEATURES))


def test_interrupted_fault_blocks_all_later_normal_windows():
    """Campagne coupée (PC éteint) : la panne n'a ni fin ni rétablissement, la suite n'est pas du NORMAL."""
    api, db, checks, fault = _timeline()
    interrupted = F.Fault(**{**fault.__dict__, "end": None, "recovered": None, "completed": False})
    rows = F.build_rows(api, db, checks, [interrupted])
    assert rows
    assert all(datetime.fromisoformat(r["window_end"]) <= fault.start for r in rows)


def test_stopped_container_outside_any_fault_is_not_normal():
    api, db, checks, fault = _timeline()
    rows = F.build_rows(api, db, checks, [])
    assert rows and all(r["api_running_ratio"] == 1.0 for r in rows)


def test_repair_before_onset_excludes_entire_fault_but_does_not_imply_recovery():
    fault = F.Fault(1, "DEPENDENCY_DB_DOWN", "db_down", T0, T0 + 8 * STEP, None, True,
                    intervention_at=T0 + STEP)
    assert fault.effective_end == fault.end
    assert F.label_window(T0 - F.WINDOW, T0 + 2 * STEP, [fault]) is None
    assert F.label_window(T0, fault.end, [fault]) is None
    assert F.label_window(fault.blocked_until, fault.blocked_until + F.WINDOW, [fault])[0] == "NORMAL"


def test_early_recovery_alone_is_also_a_cutoff():
    fault = F.Fault(1, "DEPENDENCY_DB_DOWN", "db_down", T0, T0 + 8 * STEP, T0 + 4 * STEP, True)
    assert fault.effective_end == fault.recovered
    assert F.label_window(T0 - F.WINDOW, T0 + 3 * STEP, [fault])[0] == fault.label
    assert F.label_window(T0 - F.WINDOW, fault.recovered, [fault]) is None
    assert fault.blocked_until == fault.end + F.SETTLE

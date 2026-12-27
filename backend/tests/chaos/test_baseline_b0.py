"""Baseline B0 (« restart: always ») : mesure sans intervention, équité et synthèse."""
import json
from datetime import timedelta

import pytest

from app.modules.chaos import baseline_b0 as b0
from app.modules.chaos import catalog
from app.modules.chaos.service import WAIT_REMEDIATION_SECONDS, plan_campaign
from tests.chaos.test_chaos import T0, FakeClock


class FakeWorld:
    """Docker et lab-api simulés : Docker relance seulement ce qui plante, `restart_after` secondes plus tard."""

    def __init__(self, clock, restart_after=2.0, policy="always"):
        self.clock, self.restart_after, self.policy = clock, restart_after, policy
        self.crashed_at = {}
        self.stopped = set()
        self.restarts = {"lab-db": 0, "lab-api": 0}
        self.faults: list[str] = []
        self.calls: list[str] = []

    def _settle(self):
        for name, at in list(self.crashed_at.items()):
            if self.clock.now() - at >= timedelta(seconds=self.restart_after):
                del self.crashed_at[name]
                self.restarts[name] += 1

    def _running(self, name):
        self._settle()
        return name not in self.crashed_at and name not in self.stopped

    # --- Docker
    def find(self, service):
        return service

    def inspect(self, name):
        running = self._running(name)
        return {"state": "running" if running else "exited", "started_at": f"{name}-{self.restarts[name]}",
                "restarts": self.restarts[name], "restart_policy": self.policy}

    def stop(self, name):
        self.calls.append(f"stop {name}")
        self.stopped.add(name)

    def start(self, name):
        self.calls.append(f"start {name}")
        self.stopped.discard(name)

    def crash_postgres(self, name):
        self.crashed_at[name] = self.clock.now()

    # --- lab-api
    def crash(self):
        self.faults = []
        self.crashed_at["lab-api"] = self.clock.now()

    def start_cpu(self, workers, duration):
        self.faults = ["cpu"]

    def start_errors(self, rate, duration):
        self.faults = ["errors"]

    def start_memory(self, mb, step, duration):
        self.crash()  # OOMKill : le conteneur meurt de l'intérieur

    def reset(self):
        self.calls.append("reset")
        self.faults = []

    def healthy(self):
        return self._running("lab-api") and self._running("lab-db")

    def active_faults(self):
        return list(self.faults) if self._running("lab-api") else None


@pytest.fixture
def clock():
    return FakeClock()


@pytest.mark.parametrize("code", ["api_crash", "api_memory_leak", b0.DB_CRASH])
def test_docker_repairs_what_crashes(code, clock):
    world = FakeWorld(clock)
    fault = b0.measure(code, 7, world, world, clock)
    assert fault["recovered"] and fault["restarted_by_docker"]
    # Trois contrôles réussis d'affilée, espacés de 5 s, comme SERVICE_RECOVERED.
    assert fault["service_back_seconds"] == 5.0 and fault["mttr_seconds"] == 15.0
    assert world.calls == []


@pytest.mark.parametrize("code", ["db_down", "api_cpu_burn", "api_errors_5xx"])
def test_docker_does_not_repair_the_rest_and_nothing_helps_it(code, clock):
    world = FakeWorld(clock)
    fault = b0.measure(code, 7, world, world, clock)
    assert not fault["recovered"] and fault["mttr_seconds"] is None and not fault["restarted_by_docker"]
    assert (clock.now() - T0).total_seconds() >= WAIT_REMEDIATION_SECONDS
    assert "reset" not in world.calls and not any(c.startswith("start") for c in world.calls)


def test_a_crash_not_yet_visible_is_not_a_recovery(clock):
    world = FakeWorld(clock)
    world.crash = lambda: None  # le processus n'est pas mort : aucun redémarrage prouvé
    assert not b0.measure("api_crash", 1, world, world, clock)["recovered"]


def test_campaign_replays_the_same_plan_and_writes_each_fault(clock, tmp_path):
    world, out = FakeWorld(clock), tmp_path / "b0.json"
    b0.run(world, world, per_scenario=2, seed=71, db_crash=1, out=out, clock=clock)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["complete"] is True
    assert [(f["scenario"], f["seed"]) for f in data["faults"][:-1]] == [
        (code, seed) for code, seed, _ in plan_campaign(2, 71).steps
    ]
    total = data["summary"]["TOTAL"]
    assert (total["faults"], total["recovered"], total["not_recovered"]) == (10, 4, 6)
    assert data["summary"][catalog.DEPENDENCY_DB_DOWN]["mttr_mean_seconds"] is None
    assert data["summary"][b0.DB_CRASH_LABEL]["recovered"] == 1  # à part, hors total


def test_refuses_a_lab_without_restart_always(clock):
    world = FakeWorld(clock, policy="no")
    with pytest.raises(SystemExit):
        b0.run(world, world, per_scenario=1, seed=1, clock=clock)


def test_refuses_the_lab_watched_by_recoverai(tmp_path):
    with pytest.raises(SystemExit):
        b0.main(["--seed", "1", "--out", str(tmp_path / "x.json")])

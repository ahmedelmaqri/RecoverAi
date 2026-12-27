"""Lot 4.1 — Chaos Lab : catalogue, contrôles de cible, exécution et campagnes (cahier §5.12, §7.3)."""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictException
from app.database.models import Application, ApplicationStatus, ChaosRun, ChaosScenario, Container, Environment
from app.database.seeds import seed_chaos_scenarios
from app.integrations.docker.chaos import ChaosForbiddenError, SdkChaosActuator
from app.modules.chaos import catalog, service
from app.modules.chaos.router import get_run_dispatcher
from app.main import app

T0 = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self, start=T0):
        self.current = start
        self.sleeps: list[float] = []

    def now(self):
        return self.current

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.current += timedelta(seconds=seconds)


class FakeActuator:
    def __init__(self):
        self.states: dict[str, str] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_on: set[str] = set()

    def _do(self, action, docker_id, new_state=None):
        self.calls.append((action, docker_id))
        if action in self.fail_on:
            raise RuntimeError(f"{action} impossible")
        if new_state:
            self.states[docker_id] = new_state

    def kill(self, docker_id):
        self._do("kill", docker_id, "exited")

    def stop(self, docker_id):
        self._do("stop", docker_id, "exited")

    def start(self, docker_id):
        self._do("start", docker_id, "running")

    def state(self, docker_id):
        return self.states.get(docker_id, "running")


class FakeLab:
    def __init__(self, healthy=True):
        self.calls: list[tuple] = []
        self.is_healthy = healthy

    def start_cpu(self, workers, duration_seconds):
        self.calls.append(("cpu", workers, duration_seconds))

    def start_memory(self, mb_per_step, step_seconds, duration_seconds):
        self.calls.append(("memory", mb_per_step, step_seconds, duration_seconds))

    def start_errors(self, error_rate, duration_seconds):
        self.calls.append(("errors", error_rate, duration_seconds))

    def reset(self):
        self.calls.append(("reset",))

    def healthy(self):
        return self.is_healthy


@pytest.fixture
def lab(db_session: Session, seeded_users) -> dict[str, Container]:
    """Application de laboratoire validée : lab-api et lab-db surveillés et cibles du Chaos Lab."""
    seed_chaos_scenarios(db_session)
    env = db_session.execute(select(Environment).where(Environment.name == "testing")).scalar_one()
    application = Application(
        name="recoverai-lab", compose_project="recoverai-lab", environment_id=env.id, status=ApplicationStatus.VALIDATED
    )
    other = Application(name="shop", compose_project="shop", environment_id=env.id, status=ApplicationStatus.VALIDATED)
    db_session.add_all([application, other])
    db_session.flush()
    api = Container(docker_id="a" * 64, name="recoverai-lab-lab-api-1", image="lab-api", service_name="lab-api",
                    application_id=application.id, state="running", is_monitored=True, is_chaos_target=True)
    lab_db = Container(docker_id="d" * 64, name="recoverai-lab-lab-db-1", image="postgres", service_name="lab-db",
                       application_id=application.id, state="running", is_monitored=True, is_chaos_target=True)
    load = Container(docker_id="l" * 64, name="recoverai-lab-lab-load-1", image="lab-load", service_name="lab-load",
                     application_id=application.id, state="running")
    shop = Container(docker_id="s" * 64, name="shop-api-1", image="shop", service_name="lab-api",
                     application_id=other.id, state="running", is_monitored=True)
    db_session.add_all([api, lab_db, load, shop])
    db_session.commit()
    return {"api": api, "db": lab_db, "load": load, "shop": shop}


@pytest.fixture
def dispatched():
    sent: list[int] = []
    app.dependency_overrides[get_run_dispatcher] = lambda: sent.append
    yield sent
    app.dependency_overrides.pop(get_run_dispatcher, None)


# --- catalogue ---------------------------------------------------------------------


def test_catalogue_has_five_fault_classes():
    assert {spec.label for spec in catalog.SCENARIOS} == set(catalog.FAULT_LABELS)
    assert len(catalog.FAULT_LABELS) == 5


def test_seed_is_idempotent(db_session: Session):
    seed_chaos_scenarios(db_session)
    seed_chaos_scenarios(db_session)
    db_session.commit()
    assert db_session.query(ChaosScenario).count() == 5


@pytest.mark.parametrize("spec", catalog.SCENARIOS, ids=lambda s: s.code)
def test_parameters_are_reproducible_and_bounded(spec):
    first = catalog.draw_parameters(spec, 1234)
    assert first == catalog.draw_parameters(spec, 1234)
    duration, params = first
    assert spec.min_duration_seconds <= duration <= spec.max_duration_seconds
    for name, (low, high) in spec.parameter_bounds.items():
        assert low <= params[name] <= high


# --- API ---------------------------------------------------------------------------


async def test_scenarios_visible_to_operator(client: AsyncClient, operator_headers, lab):
    response = await client.get("/api/v1/chaos/scenarios", headers=operator_headers)
    assert response.status_code == 200
    assert {s["code"] for s in response.json()} == set(catalog.SCENARIOS_BY_CODE)


async def test_operator_cannot_launch_chaos(client: AsyncClient, operator_headers, lab, dispatched):
    response = await client.post("/api/v1/chaos/runs", json={"scenario_code": "api_crash"}, headers=operator_headers)
    assert response.status_code == 403
    assert dispatched == []


async def test_admin_launches_run_on_default_target(client: AsyncClient, admin_headers, lab, dispatched):
    response = await client.post(
        "/api/v1/chaos/runs", json={"scenario_code": "db_down", "seed": 7}, headers=admin_headers
    )
    assert response.status_code == 202
    body = response.json()
    assert body["container_id"] == lab["db"].id
    assert body["label"] == catalog.DEPENDENCY_DB_DOWN
    assert body["status"] == "pending" and body["seed"] == 7
    assert dispatched == [body["id"]]


async def test_only_one_fault_at_a_time(client: AsyncClient, admin_headers, lab, dispatched):
    first = await client.post("/api/v1/chaos/runs", json={"scenario_code": "api_crash"}, headers=admin_headers)
    assert first.status_code == 202
    second = await client.post("/api/v1/chaos/runs", json={"scenario_code": "api_cpu_burn"}, headers=admin_headers)
    assert second.status_code == 409


@pytest.mark.parametrize(
    "target,code",
    [("shop", "api_crash"), ("load", "api_crash"), ("db", "api_crash")],
    ids=["hors-projet-lab", "pas-cible", "mauvais-service"],
)
async def test_target_rules(client: AsyncClient, admin_headers, lab, dispatched, target, code):
    response = await client.post(
        "/api/v1/chaos/runs", json={"scenario_code": code, "container_id": lab[target].id}, headers=admin_headers
    )
    assert response.status_code == 409
    assert dispatched == []


async def test_unknown_scenario(client: AsyncClient, admin_headers, lab, dispatched):
    response = await client.post("/api/v1/chaos/runs", json={"scenario_code": "rm_rf"}, headers=admin_headers)
    assert response.status_code == 404


async def test_list_and_get_runs(client: AsyncClient, admin_headers, operator_headers, lab, dispatched):
    created = (await client.post("/api/v1/chaos/runs", json={"scenario_code": "api_crash"}, headers=admin_headers)).json()
    page = (await client.get("/api/v1/chaos/runs?label=CONTAINER_CRASH", headers=operator_headers)).json()
    assert page["total"] == 1 and page["items"][0]["id"] == created["id"]
    detail = await client.get(f"/api/v1/chaos/runs/{created['id']}", headers=operator_headers)
    assert detail.json()["scenario_code"] == "api_crash"


# --- exécution ---------------------------------------------------------------------


def test_crash_run_kills_then_restores(db_session: Session, lab):
    run = service.create_run(db_session, "api_crash", seed=1)
    actuator, fake_lab, clock = FakeActuator(), FakeLab(), FakeClock()
    done = service.execute_run(db_session, run.id, actuator, fake_lab, clock)

    assert done.status == "completed" and done.error is None
    assert actuator.calls[0] == ("kill", lab["api"].docker_id)
    assert ("start", lab["api"].docker_id) in actuator.calls
    assert done.fault_started_at == T0.replace(tzinfo=None) or done.fault_started_at == T0
    duration = (done.fault_ended_at - done.fault_started_at).total_seconds()
    assert duration == pytest.approx(run.duration_seconds)
    assert done.recovered_at >= done.fault_ended_at


def test_db_down_restarts_database_first(db_session: Session, lab):
    run = service.create_run(db_session, "db_down", seed=2)
    actuator = FakeActuator()
    actuator.states[lab["api"].docker_id] = "exited"  # les deux arrêtés : la base doit repartir d'abord
    service.execute_run(db_session, run.id, actuator, FakeLab(), FakeClock())
    starts = [docker_id for action, docker_id in actuator.calls if action == "start"]
    assert starts == [lab["db"].docker_id, lab["api"].docker_id]


@pytest.mark.parametrize(
    "code,call",
    [("api_cpu_burn", "cpu"), ("api_memory_leak", "memory"), ("api_errors_5xx", "errors")],
)
def test_http_faults_use_drawn_parameters(db_session: Session, lab, code, call):
    run = service.create_run(db_session, code, seed=3)
    fake_lab = FakeLab()
    service.execute_run(db_session, run.id, FakeActuator(), fake_lab, FakeClock())
    injected = fake_lab.calls[0]
    assert injected[0] == call
    assert injected[-1] == run.duration_seconds
    assert ("reset",) in fake_lab.calls


def test_failed_injection_still_restores(db_session: Session, lab):
    run = service.create_run(db_session, "api_crash", seed=4)
    actuator = FakeActuator()
    actuator.fail_on.add("kill")
    done = service.execute_run(db_session, run.id, actuator, FakeLab(), FakeClock())
    assert done.status == "failed"
    assert "kill impossible" in done.error
    assert done.fault_ended_at is not None


def test_run_fails_if_lab_never_recovers(db_session: Session, lab):
    run = service.create_run(db_session, "api_errors_5xx", seed=5)
    done = service.execute_run(db_session, run.id, FakeActuator(), FakeLab(healthy=False), FakeClock())
    assert done.status == "failed"
    assert done.recovered_at is None


def test_run_cannot_be_executed_twice(db_session: Session, lab):
    run = service.create_run(db_session, "api_crash", seed=6)
    service.execute_run(db_session, run.id, FakeActuator(), FakeLab(), FakeClock())
    with pytest.raises(ConflictException):
        service.execute_run(db_session, run.id, FakeActuator(), FakeLab(), FakeClock())


def test_stale_pending_run_no_longer_blocks(db_session: Session, lab):
    run = service.create_run(db_session, "api_crash", seed=8)
    run.created_at = datetime.now(timezone.utc) - timedelta(minutes=30)
    db_session.commit()
    second = service.create_run(db_session, "db_down", seed=9)
    db_session.refresh(run)
    assert run.status == "failed" and second.status == "pending"


# --- campagnes ---------------------------------------------------------------------


def test_campaign_plan_is_reproducible():
    plan = service.plan_campaign(3, seed=42)
    assert plan.steps == service.plan_campaign(3, seed=42).steps
    assert len(plan.steps) == 15
    assert {code for code, _, _ in plan.steps} == set(catalog.SCENARIOS_BY_CODE)
    assert all(240 <= cooldown <= 360 for _, _, cooldown in plan.steps)


def test_campaign_runs_every_step(db_session: Session, lab):
    plan = service.plan_campaign(1, seed=1, cooldown_bounds=(10, 20))
    clock = FakeClock()
    runs = service.run_campaign(db_session, plan, FakeActuator(), FakeLab(), clock, initial_baseline_seconds=60)
    assert [r.status for r in runs] == ["completed"] * 5
    assert {r.campaign for r in runs} == {plan.name}
    assert clock.sleeps[0] == 60
    assert db_session.query(ChaosRun).count() == 5


# --- garde-fou Docker --------------------------------------------------------------


class _FakeDockerContainer:
    def __init__(self, project):
        self.name = "x"
        self.labels = {"com.docker.compose.project": project}
        self.killed = False

    def kill(self, signal):
        self.killed = True


class _FakeDockerClient:
    def __init__(self, container):
        self.containers = type("C", (), {"get": lambda _self, _id: container})()


@pytest.mark.parametrize("project,allowed", [("recoverai-lab", True), ("odoo19", False), (None, False)])
def test_actuator_refuses_containers_outside_lab(project, allowed):
    container = _FakeDockerContainer(project)
    actuator = SdkChaosActuator()
    actuator._client = _FakeDockerClient(container)
    if allowed:
        actuator.kill("abc")
        assert container.killed
    else:
        with pytest.raises(ChaosForbiddenError):
            actuator.kill("abc")
        assert not container.killed


# --- mesure du MTTR (lot 6) ---------------------------------------------------------


def test_wait_remediation_keeps_the_fault_until_recovery(db_session, lab):
    from app.database.models import Incident, RemediationAction, RemediationExecution
    from app.modules.remediation.evaluate import run as evaluate

    action = RemediationAction(code="start_container", name="n", description="d", risk_level="low", preconditions=[],
                               timeout_seconds=30, max_attempts=2)
    db_session.add(action)
    run = service.create_run(db_session, "api_crash", seed=1, campaign="mttr", wait_remediation=True)
    clock, actuator = FakeClock(), FakeActuator()
    original = clock.sleep

    def sleep(seconds):
        original(seconds)
        if len(clock.sleeps) == 20:
            incident = Incident(application_id=lab["api"].application_id, title="t", status="RESOLVED",
                                severity="critical", detected_at=clock.now(), last_alert_at=clock.now())
            db_session.add(RemediationExecution(
                incident=incident, action=action, container=lab["api"], status="SERVICE_RECOVERED", risk_level="low",
                origin="policy", requested_at=clock.now(), executed_at=clock.now(), recovered_at=clock.now(),
                finished_at=clock.now(), attempts=1, logs=[]))
            db_session.commit()

    clock.sleep = sleep
    service.execute_run(db_session, run.id, actuator, FakeLab(), clock)
    held = (run.fault_ended_at - run.fault_started_at).total_seconds()
    assert 3 <= held < service.WAIT_REMEDIATION_SECONDS
    report = evaluate(db_session, "mttr")
    assert report["complete"] is True
    assert report["window_seconds"] == service.WAIT_REMEDIATION_SECONDS
    fault = report["faults"][0]
    assert (fault["scenario"], fault["seed"], fault["parameters"]) == ("api_crash", 1, {})
    result = report["summary"]["CONTAINER_CRASH"]
    assert (result["faults"], result["recovered"], result["not_recovered"]) == (1, 1, 0)
    assert result["mttr_mean_seconds"] == pytest.approx(held, abs=0.2)

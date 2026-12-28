"""Laboratoire de test : une API et sa base, un faux Docker et une fausse horloge."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.database.models import (
    Application, ApplicationStatus, Container, Diagnosis, Environment, Incident,
)
from app.database.seeds import seed_remediation_actions
from app.integrations.docker import ContainerNotFoundError, DiscoveredContainer, ResourceUsage, get_docker_gateway
from app.main import app
from app.modules.remediation.router import get_remediation_dispatcher

API_ID, DB_ID = "a" * 64, "d" * 64
HEALTH = "http://lab/health"


class FakeClock:
    def __init__(self):
        self.current = datetime.now(timezone.utc)
        self.slept = 0.0

    def now(self):
        return self.current

    def sleep(self, seconds):
        self.slept += seconds
        self.current += timedelta(seconds=seconds)


class FakeDocker:
    """Lecture (gateway) et actions (actuator) sur le même état simulé."""

    def __init__(self):
        self.states = {API_ID: "running", DB_ID: "running"}
        self.labels = {i: {"com.docker.compose.project": "recoverai-lab"} for i in self.states}
        self.calls = []
        self.logs = ""
        self.fail = 0  # nombre d'actions qui échouent avant la première réussite
        self.no_effect = False
        self.api_answers = True

    def inspect_container(self, docker_id):
        if docker_id not in self.states:
            raise ContainerNotFoundError("introuvable")
        return DiscoveredContainer(docker_id, "x", "x", self.states[docker_id], labels=self.labels[docker_id])

    def container_stats(self, docker_id):
        return ResourceUsage(5.0, 50, 256)

    def container_logs(self, docker_id, since):
        return self.logs

    def _act(self, name, docker_id, state):
        self.calls.append((name, docker_id))
        if self.fail > 0:
            self.fail -= 1
            raise RuntimeError("Docker a refusé")
        if not self.no_effect:
            self.states[docker_id] = state

    def start(self, docker_id, project, timeout):
        self._act("start", docker_id, "running")

    def restart(self, docker_id, project, timeout):
        self._act("restart", docker_id, "running")

    def stop(self, docker_id, project, timeout):
        self._act("stop", docker_id, "exited")

    def http(self) -> httpx.Client:
        def answer(request):
            if self.states[API_ID] != "running" or not self.api_answers:
                raise httpx.ConnectError("refusé")
            up = self.states[DB_ID] == "running"
            body = {"dependencies": {"lab-db": "up" if up else "down"}}
            return httpx.Response(200 if up else 503, content=json.dumps(body if up else {"detail": body}))

        return httpx.Client(transport=httpx.MockTransport(answer))


class Lab:
    def __init__(self, db, environment):
        env = db.execute(select(Environment).where(Environment.name == environment)).scalar_one()
        self.db = db
        self.application = Application(name="recoverai-lab", compose_project="recoverai-lab", environment_id=env.id,
                                       status=ApplicationStatus.VALIDATED)
        db.add(self.application)
        db.flush()
        common = dict(application_id=self.application.id, state="running", is_monitored=True,
                      is_remediation_allowed=True)
        self.api = Container(docker_id=API_ID, name="lab-api-1", image="recoverai-lab-lab-api", service_name="lab-api",
                             labels={"recoverai.healthcheck.url": HEALTH}, **common)
        self.database = Container(docker_id=DB_ID, name="lab-db-1", image="postgres:16-alpine", service_name="lab-db",
                                  labels={}, **common)
        db.add_all([self.api, self.database])
        db.commit()

    def incident(self, cause=None, status="DETECTED", ago=40):
        detected = datetime.now(timezone.utc) - timedelta(seconds=ago)
        incident = Incident(application_id=self.application.id, title="Panne", status=status, severity="critical",
                            detected_at=detected, last_alert_at=detected)
        self.db.add(incident)
        self.db.flush()
        if cause:
            self.db.add(Diagnosis(incident_id=incident.id, created_at=datetime.now(timezone.utc), cause=cause,
                                  score=0.9, uncertain=False, message="m", alternatives=[], evidence={},
                                  top_features=[]))
        self.db.commit()
        return incident


@pytest.fixture
def make_lab(db_session, seeded_users):
    seed_remediation_actions(db_session)
    db_session.commit()
    return lambda environment="testing": Lab(db_session, environment)


@pytest.fixture
def docker():
    return FakeDocker()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def sent():
    return []


@pytest.fixture
def api(client, docker, sent):
    app.dependency_overrides[get_docker_gateway] = lambda: docker
    app.dependency_overrides[get_remediation_dispatcher] = lambda: sent.append
    yield client
    app.dependency_overrides.pop(get_docker_gateway, None)
    app.dependency_overrides.pop(get_remediation_dispatcher, None)

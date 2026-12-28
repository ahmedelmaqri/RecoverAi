"""Vraie classe d'action Docker, avec un faux client SDK : appels exacts et refus de sécurité."""
import docker
import pytest

from app.integrations.docker.remediation import RemediationForbiddenError, SdkRemediationActuator

PROJECT = "com.docker.compose.project"


class FakeContainer:
    def __init__(self, labels):
        self.labels = labels
        self.calls = []

    def start(self):
        self.calls.append(("start",))

    def restart(self, timeout):
        self.calls.append(("restart", timeout))

    def stop(self, timeout):
        self.calls.append(("stop", timeout))


@pytest.fixture
def sdk(monkeypatch):
    container = FakeContainer({PROJECT: "shop"})

    class Client:
        def __init__(self):
            self.containers = self

        def get(self, docker_id):
            return container

        def close(self):
            pass

    timeouts = []
    monkeypatch.setattr(docker, "from_env", lambda timeout: timeouts.append(timeout) or Client())
    container.api_timeouts = timeouts
    return container


@pytest.mark.parametrize("action, call", [("start", ("start",)), ("restart", ("restart", 10)), ("stop", ("stop", 10))])
def test_each_action_makes_one_docker_call(sdk, action, call):
    getattr(SdkRemediationActuator(), action)("a" * 64, "shop", 60)
    assert sdk.calls == [call] and sdk.api_timeouts == [60]


@pytest.mark.parametrize(
    "labels", [{PROJECT: "recoverai"}, {PROJECT: "autre"}, {}, {PROJECT: "shop", "recoverai.ignore": "true"}]
)
@pytest.mark.parametrize("action", ["start", "restart", "stop"])
def test_live_labels_are_checked_before_every_action(sdk, labels, action):
    sdk.labels = labels
    with pytest.raises(RemediationForbiddenError):
        getattr(SdkRemediationActuator(), action)("a" * 64, labels.get(PROJECT) if "ignore" in str(labels) else "shop", 60)
    assert sdk.calls == []

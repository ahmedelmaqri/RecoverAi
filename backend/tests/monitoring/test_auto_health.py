"""Sondes Docker sans label RecoverAI, sur une application Compose surveillée."""
from unittest.mock import Mock

import pytest

from app.database.models import Application, Container
from app.integrations.docker.client import container_from_attrs
from app.modules.monitoring.endpoints import api_container, health_url


def inspect(url="http://127.0.0.1/api/health", port="8082", mode="CMD", project="shop"):
    return container_from_attrs({
        "Id": "front",
        "Config": {"Healthcheck": {"Test": [mode, "wget", "-q", "-O", "/dev/null", url]},
                   "Labels": {"com.docker.compose.project": project}},
        "State": {"Status": "running"},
        "NetworkSettings": {"Ports": {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": port}]}},
    })


@pytest.mark.parametrize("params", [
    {"url": "http://external/health"}, {"url": "http://127.0.0.1/api/health?verbose=true"},
    {"url": "http://localhost:8080/health"}, {"url": "http://localhost/tasks"},
    {"mode": "CMD-SHELL"}, {"port": "90000"}, {"port": "80/test"},
])
def test_ignore_unpublished_or_unsupported_checks(params):
    assert inspect(**params).native_health_url is None


def test_native_check_and_explicit_configuration():
    app = Application(compose_project="shop")
    api = Container(application=app, service_name="api", is_monitored=True, labels={})
    docker = Mock()
    docker.inspect_container.return_value = inspect("http://localhost/health", "8181")
    assert health_url(api, docker) == "http://host.docker.internal:8181/health"
    api.labels = {"recoverai.healthcheck.url": "http://custom/health"}
    assert health_url(api, docker) == "http://custom/health"
    assert docker.inspect_container.call_count == 1


def test_proxy_requires_unique_monitored_dependency_within_project():
    app = Application(compose_project="shop")
    api = Container(application=app, service_name="backend", docker_id="back", is_monitored=True)
    front = Container(application=app, service_name="frontend", docker_id="front", is_monitored=True,
                      labels={"com.docker.compose.depends_on": "backend:service_started:false"})
    docker = Mock()
    states = {"front": inspect(), "back": inspect(port=None)}
    docker.inspect_container.side_effect = states.__getitem__
    assert api_container(app.containers) is api
    assert health_url(api, docker) == "http://host.docker.internal:8082/api/health"
    assert not api.is_remediation_allowed
    states["front"] = inspect(project="other")
    assert health_url(api, docker) is None
    states["front"] = inspect("http://localhost/health")
    assert health_url(api, docker) is None
    states["front"] = inspect()
    front.is_monitored = False
    assert health_url(api, docker) is None
    front.is_monitored = True
    front.labels = {"com.docker.compose.depends_on": "other:service_started:false"}
    assert health_url(api, docker) is None
    Container(application=app, service_name="backend", is_monitored=True)
    assert api_container(app.containers) is None
    assert health_url(api, docker) is None

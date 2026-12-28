"""Identification du service applicatif dans un seul projet Compose."""
import re

from app.database.models import Container
from app.integrations.docker import DiscoveredContainer, DockerGateway

HEALTHCHECK_URL_LABEL = "recoverai.healthcheck.url"
DEPENDS_ON = "com.docker.compose.depends_on"
_API = re.compile(r"(?:^|[-_])(api|backend)$", re.I)


def api_container(containers: list[Container]) -> Container | None:
    active = [c for c in containers if c.state != "removed"]
    declared = [c for c in active if (c.labels or {}).get(HEALTHCHECK_URL_LABEL)]
    if declared:
        return min(declared, key=lambda c: c.id)
    # Une réplique non surveillée compte aussi dans la détection des ambiguïtés.
    candidates = [c for c in active if _API.search(c.service_name or "")]
    return candidates[0] if len(candidates) == 1 and candidates[0].is_monitored else None


def _proxy(containers: list[Container], api: Container) -> Container | None:
    candidates = []
    for c in containers:
        if c.application_id != api.application_id or c.state == "removed":
            continue
        if (c.service_name or "").lower() not in ("frontend", "proxy", "nginx", "gateway", "web"):
            continue
        dependencies = {d.split(":")[0].strip() for d in (c.labels or {}).get(DEPENDS_ON, "").split(",") if d}
        if dependencies == {api.service_name}:
            candidates.append(c)
    return candidates[0] if len(candidates) == 1 and candidates[0].is_monitored else None


def health_url(container: Container, gateway: DockerGateway, *, inspected: DiscoveredContainer | None = None) -> str | None:
    """La configuration explicite prime. Sinon, lire la sonde Docker à chaque contrôle."""
    declared = (container.labels or {}).get(HEALTHCHECK_URL_LABEL)
    if declared:
        return declared
    if not container.is_monitored or not _API.search(container.service_name or ""):
        return None
    containers = container.application.containers
    if api_container(containers) is not container:
        return None
    info = inspected or gateway.inspect_container(container.docker_id)
    if info.native_health_url:
        return info.native_health_url
    # Un /health du proxy lui-même ne prouve rien sur le backend.
    proxy = _proxy(containers, container)
    if proxy:
        live = gateway.inspect_container(proxy.docker_id)
        if live.compose_project == container.application.compose_project and live.state == "running":
            url = live.native_health_url
            if url and url.rstrip("/").endswith("/api/health"):
                return url
    return None

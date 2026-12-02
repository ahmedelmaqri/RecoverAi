"""Lecture des conteneurs via le Docker SDK for Python.

Cette couche est en **lecture seule** : elle n'expose aucune méthode capable de
démarrer, arrêter ou modifier un conteneur (cahier §4.3 et §5.3 : la découverte
ne donne jamais le droit d'exécuter une action corrective).
"""
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
COMPOSE_SERVICE_LABEL = "com.docker.compose.service"


class DockerUnavailableError(RuntimeError):
    """Le démon Docker est injoignable (Docker Desktop arrêté, socket non monté…)."""


@dataclass(frozen=True)
class DiscoveredContainer:
    """Instantané d'un conteneur tel que renvoyé par l'API Docker."""

    docker_id: str
    name: str
    image: str
    state: str
    health: Optional[str] = None
    restart_count: int = 0
    ports: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)

    @property
    def compose_project(self) -> Optional[str]:
        return self.labels.get(COMPOSE_PROJECT_LABEL)

    @property
    def compose_service(self) -> Optional[str]:
        return self.labels.get(COMPOSE_SERVICE_LABEL)


class DockerGateway(Protocol):
    def list_containers(self) -> list[DiscoveredContainer]:
        """Liste tous les conteneurs (y compris arrêtés)."""
        ...


def _format_ports(raw_ports: Optional[dict[str, Any]]) -> list[str]:
    """{"8000/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8000"}]} → ["0.0.0.0:8000->8000/tcp"]."""
    formatted: list[str] = []
    for container_port, bindings in sorted((raw_ports or {}).items()):
        if not bindings:
            formatted.append(container_port)
            continue
        for binding in bindings:
            formatted.append(f"{binding.get('HostIp', '')}:{binding.get('HostPort', '')}->{container_port}")
    return formatted


def container_from_attrs(attrs: dict[str, Any]) -> DiscoveredContainer:
    """Convertit le résultat d'un `docker inspect` en DiscoveredContainer."""
    state = attrs.get("State") or {}
    config = attrs.get("Config") or {}
    network = attrs.get("NetworkSettings") or {}
    return DiscoveredContainer(
        docker_id=attrs["Id"],
        name=(attrs.get("Name") or "").lstrip("/"),
        image=config.get("Image") or attrs.get("Image", ""),
        state=state.get("Status", "unknown"),
        health=(state.get("Health") or {}).get("Status"),
        restart_count=int(attrs.get("RestartCount") or 0),
        ports=_format_ports(network.get("Ports")),
        labels=dict(config.get("Labels") or {}),
    )


class SdkDockerGateway:
    """Implémentation réelle reposant sur le socket Docker local."""

    def list_containers(self) -> list[DiscoveredContainer]:
        import docker
        from docker.errors import DockerException

        try:
            client = docker.from_env(timeout=10)
            try:
                return [container_from_attrs(c.attrs) for c in client.containers.list(all=True)]
            finally:
                client.close()
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker est injoignable : {exc}") from exc


def get_docker_gateway() -> DockerGateway:
    """Dépendance FastAPI ; remplacée par un faux client dans les tests."""
    return SdkDockerGateway()

"""Accès à l'API Docker, isolé derrière une interface simulable dans les tests."""
from app.integrations.docker.client import (
    DiscoveredContainer,
    DockerGateway,
    DockerUnavailableError,
    SdkDockerGateway,
    get_docker_gateway,
)

__all__ = [
    "DiscoveredContainer",
    "DockerGateway",
    "DockerUnavailableError",
    "SdkDockerGateway",
    "get_docker_gateway",
]

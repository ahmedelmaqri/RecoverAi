"""Actions Docker du Chaos Lab : arrêter et redémarrer les conteneurs de laboratoire.

Cette classe ne sert qu'au worker de chaos (les actions correctives ont la leur :
remediation.py). Elle vérifie avant chaque action que le conteneur
appartient au projet Compose de laboratoire (cahier §5.12, règle absolue),
en plus des contrôles déjà faits en base (is_chaos_target).
"""
from typing import Protocol

from app.core.config import get_settings
from app.integrations.docker.client import (
    COMPOSE_PROJECT_LABEL,
    ContainerNotFoundError,
    DockerUnavailableError,
)


class ChaosForbiddenError(RuntimeError):
    """Le conteneur visé n'appartient pas au projet de laboratoire."""


class ChaosActuator(Protocol):
    def kill(self, docker_id: str) -> None: ...

    def stop(self, docker_id: str) -> None: ...

    def start(self, docker_id: str) -> None: ...

    def state(self, docker_id: str) -> str: ...


class SdkChaosActuator:
    def __init__(self) -> None:
        self._client = None

    def _docker(self):
        import docker
        from docker.errors import DockerException

        if self._client is None:
            try:
                self._client = docker.from_env(timeout=30)
            except DockerException as exc:
                raise DockerUnavailableError(f"Docker est injoignable : {exc}") from exc
        return self._client

    def _lab_container(self, docker_id: str):
        from docker.errors import DockerException, NotFound

        try:
            container = self._docker().containers.get(docker_id)
        except NotFound as exc:
            raise ContainerNotFoundError(f"Conteneur {docker_id[:12]} introuvable.") from exc
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker est injoignable : {exc}") from exc
        project = (container.labels or {}).get(COMPOSE_PROJECT_LABEL)
        if project != get_settings().chaos_lab_compose_project:
            raise ChaosForbiddenError(
                f"Refusé : {container.name} n'appartient pas au projet de laboratoire (projet {project!r})."
            )
        return container

    def _call(self, docker_id: str, action: str, **kwargs) -> None:
        from docker.errors import DockerException

        container = self._lab_container(docker_id)
        try:
            getattr(container, action)(**kwargs)
        except DockerException as exc:
            raise DockerUnavailableError(f"Action {action} impossible : {exc}") from exc

    def kill(self, docker_id: str) -> None:
        self._call(docker_id, "kill", signal="SIGKILL")

    def stop(self, docker_id: str) -> None:
        self._call(docker_id, "stop", timeout=10)

    def start(self, docker_id: str) -> None:
        self._call(docker_id, "start")

    def state(self, docker_id: str) -> str:
        container = self._lab_container(docker_id)
        container.reload()
        return (container.attrs.get("State") or {}).get("Status", "unknown")

    # --- Baseline B0 (« restart: always », sans RecoverAI) ---

    def find(self, service: str) -> str:
        """Identifiant du conteneur du service dans le projet de laboratoire."""
        project = get_settings().chaos_lab_compose_project
        found = self._docker().containers.list(
            all=True, filters={"label": [f"{COMPOSE_PROJECT_LABEL}={project}", f"com.docker.compose.service={service}"]}
        )
        if len(found) != 1:
            raise ContainerNotFoundError(f"{len(found)} conteneur(s) {service} dans le projet {project}, 1 attendu.")
        return found[0].id

    def inspect(self, docker_id: str) -> dict:
        container = self._lab_container(docker_id)
        state = container.attrs.get("State") or {}
        policy = (container.attrs.get("HostConfig") or {}).get("RestartPolicy") or {}
        return {
            "state": state.get("Status", "unknown"),
            "started_at": state.get("StartedAt"),
            "restarts": container.attrs.get("RestartCount", 0),
            "restart_policy": policy.get("Name"),
        }

    def crash_postgres(self, docker_id: str) -> None:
        """PostgreSQL s'arrête brutalement de l'intérieur (SIGQUIT) : pour Docker, c'est un plantage."""
        self._call(docker_id, "exec_run", cmd=["kill", "-QUIT", "1"])

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

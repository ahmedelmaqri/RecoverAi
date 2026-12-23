"""Actions Docker de la remédiation : démarrer, redémarrer, arrêter. Rien d'autre.

Utilisée seulement par le worker de remédiation. Avant chaque action, elle relit
les labels du conteneur dans Docker et refuse RecoverAI lui-même, les conteneurs
marqués « recoverai.ignore » et tout conteneur qui n'est pas du projet attendu
(cahier §4.3), en plus des contrôles déjà faits en base.
"""
from typing import Protocol

from app.core.config import get_settings
from app.integrations.docker.client import (
    COMPOSE_PROJECT_LABEL,
    ContainerNotFoundError,
    DockerUnavailableError,
)

IGNORE_LABEL = "recoverai.ignore"


class RemediationForbiddenError(RuntimeError):
    """Le conteneur visé ne peut pas être modifié par RecoverAI."""


def refusal_reason(labels: dict[str, str], expected_project: str) -> str | None:
    project = labels.get(COMPOSE_PROJECT_LABEL)
    if project == get_settings().recoverai_compose_project:
        return "RecoverAI n'agit jamais sur ses propres conteneurs"
    if labels.get(IGNORE_LABEL, "").strip().lower() == "true":
        return "conteneur exclu par le label recoverai.ignore"
    if not project or project != expected_project:
        return f"conteneur du projet {project!r}, attendu {expected_project!r}"
    return None


class RemediationActuator(Protocol):
    def start(self, docker_id: str, project: str, timeout: int) -> None: ...

    def restart(self, docker_id: str, project: str, timeout: int) -> None: ...

    def stop(self, docker_id: str, project: str, timeout: int) -> None: ...


class SdkRemediationActuator:
    def _call(self, docker_id: str, project: str, api_timeout: int, action: str, **kwargs) -> None:
        import docker
        import requests
        from docker.errors import DockerException, NotFound

        client = None
        try:
            client = docker.from_env(timeout=api_timeout)
            container = client.containers.get(docker_id)
            reason = refusal_reason(container.labels or {}, project)
            if reason:
                raise RemediationForbiddenError(f"Refusé : {reason}.")
            getattr(container, action)(**kwargs)
        except NotFound as exc:
            raise ContainerNotFoundError(f"Conteneur {docker_id[:12]} introuvable.") from exc
        except (DockerException, requests.exceptions.RequestException) as exc:
            raise DockerUnavailableError(f"Action {action} impossible : {exc}") from exc
        finally:
            if client is not None:
                client.close()

    def start(self, docker_id: str, project: str, timeout: int) -> None:
        self._call(docker_id, project, timeout, "start")

    def restart(self, docker_id: str, project: str, timeout: int) -> None:
        # 10 s pour s'arrêter proprement, puis arrêt forcé par Docker.
        self._call(docker_id, project, timeout, "restart", timeout=10)

    def stop(self, docker_id: str, project: str, timeout: int) -> None:
        self._call(docker_id, project, timeout, "stop", timeout=10)

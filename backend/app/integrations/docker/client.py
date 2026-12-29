"""Lecture des conteneurs via le Docker SDK for Python.

Cette couche est en **lecture seule** : elle n'expose aucune méthode capable de
démarrer, arrêter ou modifier un conteneur (cahier §4.3 et §5.3 : la découverte
et la collecte ne donnent jamais le droit d'exécuter une action corrective).
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from json import JSONDecodeError
from typing import Any, Iterator, Optional, Protocol

COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
COMPOSE_SERVICE_LABEL = "com.docker.compose.service"
LOG_RETRY_LIMIT = 5000


class DockerUnavailableError(RuntimeError):
    """Le démon Docker est injoignable (Docker Desktop arrêté, socket non monté…)."""


class ContainerNotFoundError(RuntimeError):
    """Le conteneur n'existe plus côté Docker."""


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
    exit_code: Optional[int] = None
    oom_killed: Optional[bool] = None
    native_health_url: Optional[str] = None
    created_at: Optional[datetime] = None

    @property
    def compose_project(self) -> Optional[str]:
        return self.labels.get(COMPOSE_PROJECT_LABEL)

    @property
    def compose_service(self) -> Optional[str]:
        return self.labels.get(COMPOSE_SERVICE_LABEL)


@dataclass(frozen=True)
class ResourceUsage:
    cpu_percent: Optional[float]
    memory_usage_bytes: Optional[int]
    memory_limit_bytes: Optional[int]

    @property
    def memory_percent(self) -> Optional[float]:
        if self.memory_usage_bytes is None or not self.memory_limit_bytes:
            return None
        return round(100.0 * self.memory_usage_bytes / self.memory_limit_bytes, 2)


class DockerGateway(Protocol):
    def list_containers(self) -> list[DiscoveredContainer]:
        """Liste tous les conteneurs (y compris arrêtés)."""
        ...

    def inspect_container(self, docker_id: str) -> DiscoveredContainer:
        """État courant d'un conteneur (lève ContainerNotFoundError s'il a disparu)."""
        ...

    def container_stats(self, docker_id: str) -> ResourceUsage:
        """Consommation CPU / mémoire instantanée d'un conteneur en marche."""
        ...

    def container_logs(self, docker_id: str, since: datetime, *, until: Optional[datetime] = None) -> str:
        """Logs stdout/stderr depuis `since` inclus jusqu'à `until` exclu."""
        ...

    def tail_logs(self, docker_id: str, limit: int) -> str:
        """Dernières lignes horodatées sans ouvrir de flux permanent."""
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


_LOCAL_CHECK = re.compile(
    r"http://(?:127\.0\.0\.1|localhost)(?::([0-9]{1,5}))?"
    r"(/(?:api/health|healthz?|actuator/health|readyz?)/?)"
)


def _published_health_url(config: dict, network: dict) -> Optional[str]:
    """Réutilise une sonde HTTP Docker locale sur son port réellement publié.

    Ne conserve ni n'exécute la commande Docker. Aucun hôte, paramètre ou
    chemin arbitraire fourni par l'image ne passe dans l'URL de supervision.
    """
    test = (config.get("Healthcheck") or {}).get("Test") or []
    if len(test) < 3 or test[0] != "CMD" or test[1].rsplit("/", 1)[-1] not in ("curl", "wget"):
        return None
    match = _LOCAL_CHECK.fullmatch(test[-1])
    if not match:
        return None
    internal = match[1] or "80"
    bindings = (network.get("Ports") or {}).get(f"{internal}/tcp") or []
    ports = {b.get("HostPort") for b in bindings if b.get("HostIp") in ("127.0.0.1", "0.0.0.0")}
    if len(ports) != 1:
        return None
    port = ports.pop()
    if not port or not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        return None
    return f"http://host.docker.internal:{port}{match[2]}"


def container_from_attrs(attrs: dict[str, Any]) -> DiscoveredContainer:
    """Convertit le résultat d'un `docker inspect` en DiscoveredContainer."""
    state = attrs.get("State") or {}
    config = attrs.get("Config") or {}
    network = attrs.get("NetworkSettings") or {}
    # Created reste fixe même quand State.StartedAt change après un restart.
    created = attrs.get("Created")
    try:
        created_at = datetime.fromisoformat(created) if isinstance(created, str) else None
    except ValueError:
        created_at = None
    if created_at is not None and created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return DiscoveredContainer(
        created_at=created_at,
        docker_id=attrs["Id"],
        name=(attrs.get("Name") or "").lstrip("/"),
        image=config.get("Image") or attrs.get("Image", ""),
        state=state.get("Status", "unknown"),
        health=(state.get("Health") or {}).get("Status"),
        restart_count=int(attrs.get("RestartCount") or 0),
        ports=_format_ports(network.get("Ports")),
        labels=dict(config.get("Labels") or {}),
        exit_code=state.get("ExitCode"),
        oom_killed=state.get("OOMKilled"),
        native_health_url=_published_health_url(config, network),
    )


def usage_from_stats(stats: dict[str, Any]) -> ResourceUsage:
    """Calcule CPU % et mémoire comme `docker stats`.

    CPU % = Δ(usage conteneur) / Δ(usage système) × nombre de CPU × 100.
    Mémoire = usage − cache de fichiers inactif (cgroup v2 : inactive_file, v1 : total_inactive_file).
    Une valeur impossible à calculer reste None (jamais 0 par défaut).
    """
    cpu = stats.get("cpu_stats") or {}
    precpu = stats.get("precpu_stats") or {}
    cpu_percent: Optional[float] = None
    try:
        cpu_delta = cpu["cpu_usage"]["total_usage"] - precpu["cpu_usage"]["total_usage"]
        system_delta = cpu["system_cpu_usage"] - precpu["system_cpu_usage"]
        online = cpu.get("online_cpus") or len(cpu["cpu_usage"].get("percpu_usage") or []) or 1
        if system_delta > 0 and cpu_delta >= 0:
            cpu_percent = round(cpu_delta / system_delta * online * 100.0, 2)
    except (KeyError, TypeError):
        cpu_percent = None

    memory = stats.get("memory_stats") or {}
    usage = memory.get("usage")
    limit = memory.get("limit")
    if usage is not None:
        details = memory.get("stats") or {}
        cache = details.get("inactive_file", details.get("total_inactive_file", 0))
        usage = max(0, usage - cache)
    return ResourceUsage(cpu_percent=cpu_percent, memory_usage_bytes=usage, memory_limit_bytes=limit or None)


class SdkDockerGateway:
    """Implémentation réelle reposant sur le socket Docker local (un client réutilisé)."""

    def __init__(self) -> None:
        self._client = None

    def _docker(self):
        import docker
        from docker.errors import DockerException

        if self._client is None:
            try:
                self._client = docker.from_env(timeout=10)
            except DockerException as exc:
                raise DockerUnavailableError(f"Docker est injoignable : {exc}") from exc
        return self._client

    def _get(self, docker_id: str):
        from docker.errors import DockerException, NotFound

        try:
            return self._docker().containers.get(docker_id)
        except NotFound as exc:
            raise ContainerNotFoundError(f"Conteneur {docker_id[:12]} introuvable.") from exc
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker est injoignable : {exc}") from exc

    def list_containers(self) -> list[DiscoveredContainer]:
        from docker.errors import DockerException

        try:
            return [container_from_attrs(c.attrs) for c in self._docker().containers.list(all=True)]
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker est injoignable : {exc}") from exc

    def inspect_container(self, docker_id: str) -> DiscoveredContainer:
        return container_from_attrs(self._get(docker_id).attrs)

    def container_stats(self, docker_id: str) -> ResourceUsage:
        from docker.errors import DockerException

        try:
            return usage_from_stats(self._get(docker_id).stats(stream=False))
        except (DockerException, JSONDecodeError) as exc:
            raise DockerUnavailableError(f"Lecture des stats impossible : {exc}") from exc

    @staticmethod
    def _read_logs(container, **options) -> bytes:
        from docker.errors import DockerException
        from requests.exceptions import RequestException

        try:
            raw = container.logs(stdout=True, stderr=True, timestamps=True, follow=False, **options)
        except (DockerException, RequestException) as exc:
            raise DockerUnavailableError("Lecture des logs impossible.") from exc
        # Le démon peut renvoyer une erreur dans le flux, même après des lignes valides.
        # Les messages de l'application, eux, commencent par un horodatage Docker.
        if raw.startswith(b"Error grabbing logs:") or b"\nError grabbing logs:" in raw:
            raise DockerUnavailableError("Journal Docker illisible.")
        return raw

    def container_logs(self, docker_id: str, since: datetime, *, until: Optional[datetime] = None) -> str:
        container = self._get(docker_id)
        try:
            raw = self._read_logs(container, since=since)
        except DockerUnavailableError:
            # Une ancienne entrée corrompue peut bloquer le parcours depuis le début
            # du fichier. Docker peut encore lire les entrées récentes depuis la fin.
            raw = self._read_logs(container, since=since, tail=LOG_RETRY_LIMIT)
            if len(raw.splitlines()) >= LOG_RETRY_LIMIT:
                raise DockerUnavailableError("Fenêtre de logs Docker potentiellement tronquée.") from None

        # Le SDK arrondit since à la seconde. Filtrer précisément évite de
        # recompter une ligne lors de deux collectes consécutives.
        messages = []
        for line in raw.decode("utf-8", errors="replace").split("\n"):
            if not line:
                continue
            stamp, sep, message = line.partition(" ")
            try:
                at = datetime.fromisoformat(stamp)
            except ValueError:
                raise DockerUnavailableError("Horodatage Docker illisible.") from None
            if not sep or at.tzinfo is None:
                raise DockerUnavailableError("Ligne de journal Docker incomplète.")
            if at >= since and (until is None or at < until):
                messages.append(message)
        return "\n".join(messages)

    def tail_logs(self, docker_id: str, limit: int) -> str:
        raw = self._read_logs(self._get(docker_id), tail=limit)
        return raw.decode("utf-8", errors="replace")

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None


def get_docker_gateway() -> Iterator[DockerGateway]:
    """Dépendance FastAPI ; remplacée par un faux client dans les tests."""
    gateway = SdkDockerGateway()
    try:
        yield gateway
    finally:
        gateway.close()

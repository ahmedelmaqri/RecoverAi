"""Catalogue fermé des actions de remédiation (cahier §5.8, §5.9).

Rien n'est saisi librement : une action hors de ce fichier n'existe pas.

Pour chaque cause, `CAUSES` dit quelles actions sont adaptées, sur quelle cible
(l'API ou sa base) et avec quelle compatibilité (1 = la mieux adaptée).
Règle métier : pour DEPENDENCY_DB_DOWN, l'action vise la base, jamais l'API ;
redémarrer l'API ne ramènerait pas la base.
"""
import re
from dataclasses import dataclass
from typing import Optional

from app.database.models import Container
from app.modules.chaos.catalog import (
    APP_ERROR_5XX,
    CONTAINER_CRASH,
    CPU_SATURATION,
    DEPENDENCY_DB_DOWN,
    MEMORY_EXHAUSTION,
)
from app.modules.monitoring.collector import HEALTHCHECK_URL_LABEL

LOW, HIGH = "low", "high"

START = "start_container"
RESTART = "restart_container"
STOP = "stop_container"
HEALTH_CHECK = "run_health_check"

API, DATABASE = "api", "database"

_DATABASE_IMAGE = re.compile(r"(^|/)(postgres|postgis|mysql|mariadb|mongo|redis|valkey)([:@-]|$)")


@dataclass(frozen=True)
class ActionSpec:
    code: str
    name: str
    description: str
    risk_level: str
    # États Docker dans lesquels l'action a un sens, et état attendu ensuite.
    allowed_states: tuple[str, ...]
    expected_state: str
    timeout_seconds: int = 30
    max_attempts: int = 2

    @property
    def preconditions(self) -> list[str]:
        return [
            "application validée",
            "conteneur surveillé",
            "remédiation autorisée sur le conteneur",
            "conteneur présent et du bon projet, jamais RecoverAI lui-même",
            f"état du conteneur : {' ou '.join(self.allowed_states)}",
            "incident ouvert, sans autre remédiation en cours sur l'application",
        ]


STOPPED_STATES = ("exited", "created")

ACTIONS: tuple[ActionSpec, ...] = (
    ActionSpec(
        START,
        "Démarrer le conteneur",
        "Démarre un conteneur arrêté et autorisé. Aucun service en marche n'est interrompu.",
        LOW,
        allowed_states=STOPPED_STATES,
        expected_state="running",
    ),
    ActionSpec(
        RESTART,
        "Redémarrer le conteneur",
        "Redémarre un conteneur autorisé. Coupure de quelques secondes ; risque élevé si la cible est une base de données.",
        LOW,
        allowed_states=("running",),
        expected_state="running",
        timeout_seconds=60,
    ),
    ActionSpec(
        HEALTH_CHECK,
        "Relancer le health check",
        "Interroge de nouveau le service, sans modifier le conteneur.",
        LOW,
        allowed_states=("running",),
        expected_state="running",
        max_attempts=1,
    ),
    ActionSpec(
        STOP,
        "Arrêter le conteneur",
        "Arrête un conteneur autorisé pour protéger la machine. Le service reste coupé jusqu'à une action humaine.",
        HIGH,
        allowed_states=("running",),
        expected_state="exited",
        max_attempts=1,
    ),
)
ACTIONS_BY_CODE = {spec.code: spec for spec in ACTIONS}

# cause → (action, cible, compatibilité, raison)
CAUSES: dict[str, tuple[tuple[str, str, float, str], ...]] = {
    CONTAINER_CRASH: (
        (START, API, 1.0, "Le conteneur s'est arrêté brutalement : le démarrer rétablit le service."),
    ),
    MEMORY_EXHAUSTION: (
        (START, API, 1.0, "Le conteneur a été tué par manque de mémoire : le démarrer repart d'une mémoire vide."),
        (RESTART, API, 1.0, "La mémoire approche de sa limite : un redémarrage la libère avant l'arrêt brutal."),
        (STOP, API, 0.2, "Dernier recours si la fuite de mémoire revient après chaque redémarrage."),
    ),
    CPU_SATURATION: (
        (RESTART, API, 1.0, "Un traitement occupe tout le processeur : un redémarrage l'interrompt."),
        (STOP, API, 0.2, "Dernier recours si la saturation revient après chaque redémarrage."),
    ),
    DEPENDENCY_DB_DOWN: (
        (START, DATABASE, 1.0, "La base de données est arrêtée : c'est elle qu'il faut démarrer, pas l'API."),
        (RESTART, DATABASE, 0.8, "La base tourne mais ne répond plus à l'API : c'est elle qu'il faut redémarrer."),
        (HEALTH_CHECK, API, 0.3, "Vérifie si l'API joint de nouveau sa base."),
    ),
    APP_ERROR_5XX: (
        (RESTART, API, 0.8, "L'application répond des erreurs 500 : un redémarrage efface un état interne corrompu."),
        (HEALTH_CHECK, API, 0.3, "Vérifie si les erreurs ont cessé d'elles-mêmes."),
    ),
}


def is_database(container: Container) -> bool:
    return bool(_DATABASE_IMAGE.search((container.image or "").lower()))


def risk_for(spec: ActionSpec, container: Container) -> str:
    """Risque de l'action sur cette cible : redémarrer une base coupe tous ses clients."""
    if spec.code == RESTART and is_database(container):
        return HIGH
    return spec.risk_level


def find_role(containers: list[Container], role: str) -> Optional[Container]:
    """API : conteneur qui déclare un health check HTTP. Base : conteneur dont l'image est une base."""
    for container in sorted(containers, key=lambda c: c.id):
        if role == DATABASE and is_database(container):
            return container
        if role == API and (container.labels or {}).get(HEALTHCHECK_URL_LABEL):
            return container
    return None

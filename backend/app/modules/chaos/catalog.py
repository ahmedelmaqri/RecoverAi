"""Catalogue fermé des 5 scénarios de panne (cahier des charges §5.7 et §5.12).

Aucun scénario n'est saisi librement : seuls ceux-ci existent. Chacun précise sa
cible, sa classe de cause (l'étiquette), ses bornes de durée et d'intensité, et
sa procédure d'arrêt garantie (voir service.restore_lab).
"""
import random
from dataclasses import dataclass, field
from typing import Any

# Classes de causes du diagnostic (NORMAL = absence de panne, jamais injectée).
NORMAL = "NORMAL"
CONTAINER_CRASH = "CONTAINER_CRASH"
MEMORY_EXHAUSTION = "MEMORY_EXHAUSTION"
CPU_SATURATION = "CPU_SATURATION"
DEPENDENCY_DB_DOWN = "DEPENDENCY_DB_DOWN"
APP_ERROR_5XX = "APP_ERROR_5XX"

FAULT_LABELS = (CONTAINER_CRASH, MEMORY_EXHAUSTION, CPU_SATURATION, DEPENDENCY_DB_DOWN, APP_ERROR_5XX)
ALL_LABELS = (NORMAL, *FAULT_LABELS)

API_SERVICE = "lab-api"
DB_SERVICE = "lab-db"

# Méthodes d'injection : via Docker (arrêt d'un conteneur) ou via les endpoints /faults de lab-api.
DOCKER_KILL = "docker_kill"
DOCKER_STOP = "docker_stop"
LAB_CPU = "lab_cpu"
LAB_MEMORY = "lab_memory"
LAB_ERRORS = "lab_errors"


@dataclass(frozen=True)
class ScenarioSpec:
    code: str
    label: str
    name: str
    description: str
    target_service: str
    method: str
    min_duration_seconds: float = 60.0
    max_duration_seconds: float = 180.0
    # nom → (min, max) ; un couple d'entiers donne un tirage entier.
    parameter_bounds: dict[str, tuple[Any, Any]] = field(default_factory=dict)


SCENARIOS: tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        code="api_crash",
        label=CONTAINER_CRASH,
        name="Plantage de l'API de lab",
        description="Arrêt brutal (SIGKILL) du conteneur lab-api, qui reste arrêté pendant la durée de la panne.",
        target_service=API_SERVICE,
        method=DOCKER_KILL,
    ),
    ScenarioSpec(
        code="api_memory_leak",
        label=MEMORY_EXHAUSTION,
        name="Fuite mémoire de l'API de lab",
        description="lab-api alloue de la mémoire par paliers jusqu'à la fin de la panne ou jusqu'à l'OOMKill (limite 256 Mo).",
        target_service=API_SERVICE,
        method=LAB_MEMORY,
        parameter_bounds={"mb_per_step": (2, 12), "step_seconds": (1.0, 2.0)},
    ),
    ScenarioSpec(
        code="api_cpu_burn",
        label=CPU_SATURATION,
        name="Saturation CPU de l'API de lab",
        description="Boucles de calcul dans lab-api, bornées par la limite de 0,5 CPU du conteneur.",
        target_service=API_SERVICE,
        method=LAB_CPU,
        parameter_bounds={"workers": (1, 3)},
    ),
    ScenarioSpec(
        code="db_down",
        label=DEPENDENCY_DB_DOWN,
        name="Arrêt de la base de lab",
        description="Arrêt du conteneur lab-db : lab-api tourne toujours mais sa dépendance est injoignable.",
        target_service=DB_SERVICE,
        method=DOCKER_STOP,
    ),
    ScenarioSpec(
        code="api_errors_5xx",
        label=APP_ERROR_5XX,
        name="Erreurs 500 de l'API de lab",
        description="Une fraction des requêtes métier de lab-api échoue avec une erreur 500.",
        target_service=API_SERVICE,
        method=LAB_ERRORS,
        parameter_bounds={"error_rate": (0.3, 0.9)},
    ),
)

SCENARIOS_BY_CODE = {spec.code: spec for spec in SCENARIOS}


def draw_parameters(spec: ScenarioSpec, seed: int) -> tuple[float, dict[str, Any]]:
    """Tire la durée et l'intensité dans les bornes du scénario, de façon reproductible."""
    rng = random.Random(seed)
    duration = round(rng.uniform(spec.min_duration_seconds, spec.max_duration_seconds), 1)
    params: dict[str, Any] = {}
    for name, (low, high) in sorted(spec.parameter_bounds.items()):
        if isinstance(low, int) and isinstance(high, int):
            params[name] = rng.randint(low, high)
        else:
            params[name] = round(rng.uniform(low, high), 2)
    return duration, params

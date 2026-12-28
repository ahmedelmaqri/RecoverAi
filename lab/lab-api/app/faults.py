"""Pannes injectables dans lab-api (cahier des charges §5.12).

Chaque panne a une durée bornée et s'arrête toujours d'elle-même ; `reset()`
les arrête toutes immédiatement. Les limites mem_limit / cpus du conteneur
protègent le PC : une fuite mémoire se termine au pire par un OOMKill.
"""
import logging
import os
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

logger = logging.getLogger("lab-api.faults")

MAX_DURATION_SECONDS = 600
# Même code de sortie qu'un SIGKILL.
CRASH_EXIT_CODE = 137


@dataclass
class _ActiveFault:
    kind: str
    params: dict
    started_at: float
    ends_at: float
    stop_event: threading.Event = field(default_factory=threading.Event)
    threads: list[threading.Thread] = field(default_factory=list)


class FaultManager:
    """Pilote les pannes CPU, mémoire et erreurs 5xx (une de chaque type à la fois)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, rng: Optional[random.Random] = None):
        self._clock = clock
        self._rng = rng or random.Random()
        self._lock = threading.Lock()
        self._faults: dict[str, _ActiveFault] = {}
        self._memory: list[bytearray] = []

    # --- état -------------------------------------------------------------

    def _expire(self) -> None:
        now = self._clock()
        for kind, fault in list(self._faults.items()):
            if now >= fault.ends_at or fault.stop_event.is_set():
                self._stop(kind)

    def _stop(self, kind: str) -> None:
        fault = self._faults.pop(kind, None)
        if fault is None:
            return
        fault.stop_event.set()
        if kind == "memory":
            self._memory.clear()
        logger.info("Panne %s arrêtée.", kind)

    def active(self) -> list[dict]:
        with self._lock:
            self._expire()
            now = self._clock()
            return [
                {
                    "kind": f.kind,
                    "params": f.params,
                    "remaining_seconds": round(max(0.0, f.ends_at - now), 1),
                }
                for f in self._faults.values()
            ]

    def reset(self) -> None:
        with self._lock:
            for kind in list(self._faults):
                self._stop(kind)

    def _start(self, kind: str, params: dict, duration: float) -> _ActiveFault:
        if not 0 < duration <= MAX_DURATION_SECONDS:
            raise ValueError(f"La durée doit être comprise entre 0 et {MAX_DURATION_SECONDS} s.")
        self._stop(kind)
        now = self._clock()
        fault = _ActiveFault(kind=kind, params=params, started_at=now, ends_at=now + duration)
        self._faults[kind] = fault
        logger.warning("Panne %s démarrée : %s, durée %.0f s.", kind, params, duration)
        return fault

    # --- erreurs 5xx --------------------------------------------------------

    def start_errors(self, error_rate: float, duration: float) -> None:
        if not 0 < error_rate <= 1:
            raise ValueError("Le taux d'erreur doit être compris entre 0 et 1.")
        with self._lock:
            self._start("errors", {"error_rate": error_rate}, duration)

    def should_fail(self) -> bool:
        """Tire au sort si la requête courante doit échouer en 500."""
        with self._lock:
            self._expire()
            fault = self._faults.get("errors")
            return fault is not None and self._rng.random() < fault.params["error_rate"]

    # --- plantage -----------------------------------------------------------

    def crash(self, delay_seconds: float = 0.2, exit_process: Callable[[int], None] = os._exit) -> None:
        """Le processus meurt de lui-même, juste après avoir répondu.

        Docker considère `docker kill` comme un arrêt volontaire et ne relance pas le
        conteneur, même avec « restart: always ». Un vrai plantage vient de l'intérieur :
        c'est ce qu'il faut pour mesurer équitablement la baseline B0.
        """
        logger.critical("Plantage simulé : arrêt immédiat du processus.")
        timer = threading.Timer(delay_seconds, exit_process, args=(CRASH_EXIT_CODE,))
        timer.daemon = True
        timer.start()

    # --- CPU ----------------------------------------------------------------

    def start_cpu(self, workers: int, duration: float) -> None:
        if not 1 <= workers <= 4:
            raise ValueError("Le nombre de workers doit être compris entre 1 et 4.")
        with self._lock:
            fault = self._start("cpu", {"workers": workers}, duration)
            for _ in range(workers):
                thread = threading.Thread(target=self._burn_cpu, args=(fault,), daemon=True)
                fault.threads.append(thread)
                thread.start()

    def _burn_cpu(self, fault: _ActiveFault) -> None:
        while not fault.stop_event.is_set() and self._clock() < fault.ends_at:
            sum(i * i for i in range(10_000))

    # --- mémoire ------------------------------------------------------------

    def start_memory(self, mb_per_step: int, step_seconds: float, duration: float) -> None:
        if not 1 <= mb_per_step <= 64:
            raise ValueError("mb_per_step doit être compris entre 1 et 64.")
        if not 0.1 <= step_seconds <= 60:
            raise ValueError("step_seconds doit être compris entre 0.1 et 60.")
        with self._lock:
            fault = self._start(
                "memory", {"mb_per_step": mb_per_step, "step_seconds": step_seconds}, duration
            )
            thread = threading.Thread(target=self._leak_memory, args=(fault,), daemon=True)
            fault.threads.append(thread)
            thread.start()

    def _leak_memory(self, fault: _ActiveFault) -> None:
        mb_per_step = fault.params["mb_per_step"]
        while not fault.stop_event.wait(fault.params["step_seconds"]):
            if self._clock() >= fault.ends_at:
                break
            # bytearray initialisé à zéro : les pages sont réellement allouées.
            self._memory.append(bytearray(mb_per_step * 1024 * 1024))
        with self._lock:
            if self._faults.get("memory") is fault:
                self._stop("memory")

    def leaked_megabytes(self) -> int:
        return sum(len(chunk) for chunk in self._memory) // (1024 * 1024)

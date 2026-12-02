"""Limitation des tentatives de connexion (cahier des charges §4.2).

Fenêtre glissante en mémoire : après `max_attempts` échecs sur `window_seconds`
pour une même clé (IP + email), les tentatives suivantes sont refusées jusqu'à
l'expiration du plus ancien échec de la fenêtre. Une connexion réussie remet le
compteur à zéro.

Limite connue : l'état est propre au processus. Suffisant pour le déploiement
local mono-processus actuel ; à déplacer vers Redis si l'API passe en multi-workers.
"""
import time
from collections import deque
from collections.abc import Callable
from functools import lru_cache
from threading import Lock

from app.core.config import get_settings


class LoginAttemptLimiter:
    def __init__(
        self,
        max_attempts: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_attempts < 1 or window_seconds < 1:
            raise ValueError("max_attempts et window_seconds doivent être >= 1.")
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        failures = self._failures.get(key, deque())
        while failures and now - failures[0] >= self.window_seconds:
            failures.popleft()
        if failures:
            self._failures[key] = failures
        else:
            self._failures.pop(key, None)
        return failures

    def retry_after(self, key: str) -> int:
        """Secondes avant une nouvelle tentative autorisée (0 si non bloqué)."""
        with self._lock:
            now = self._clock()
            failures = self._prune(key, now)
            if len(failures) < self.max_attempts:
                return 0
            return max(1, int(self.window_seconds - (now - failures[0]) + 0.999))

    def register_failure(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            failures = self._prune(key, now)
            failures.append(now)
            self._failures[key] = failures

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


@lru_cache
def get_login_limiter() -> LoginAttemptLimiter:
    settings = get_settings()
    return LoginAttemptLimiter(
        max_attempts=settings.login_max_attempts,
        window_seconds=settings.login_lockout_window_seconds,
    )

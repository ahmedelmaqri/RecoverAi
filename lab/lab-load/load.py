"""lab-load — générateur de trafic variable vers lab-api (cahier des charges §5.12).

Le débit suit une base sinusoïdale (cycle d'activité), avec des pics et des
creux aléatoires et du bruit, pour que le fonctionnement « normal » ne soit pas
artificiellement plat. Seule la bibliothèque standard est utilisée.

Variables d'environnement :
  LAB_API_URL (http://lab-api:8000), LOAD_BASE_RPS (4), LOAD_PERIOD_SECONDS (900),
  LOAD_MAX_RPS (20), LOAD_SEED (vide = aléatoire), LOAD_WORKERS (8).
"""
import json
import logging
import math
import os
import random
import signal
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [lab-load] %(message)s")
logger = logging.getLogger("lab-load")


@dataclass
class _Episode:
    factor: float
    remaining: float


class TrafficShaper:
    """Calcule le débit cible (requêtes/s) seconde après seconde."""

    def __init__(
        self,
        rng: random.Random,
        base_rps: float = 4.0,
        period_seconds: float = 900.0,
        amplitude: float = 0.5,
        noise: float = 0.15,
        spike_probability: float = 1 / 600,  # environ un pic toutes les 10 min
        trough_probability: float = 1 / 900,  # environ un creux toutes les 15 min
        max_rps: float = 20.0,
    ):
        self.rng = rng
        self.base_rps = base_rps
        self.period_seconds = period_seconds
        self.amplitude = amplitude
        self.noise = noise
        self.spike_probability = spike_probability
        self.trough_probability = trough_probability
        self.max_rps = max_rps
        self.episode: Optional[_Episode] = None

    def _update_episode(self, dt: float) -> float:
        if self.episode is not None:
            self.episode.remaining -= dt
            if self.episode.remaining <= 0:
                self.episode = None
        if self.episode is None:
            draw = self.rng.random()
            if draw < self.spike_probability * dt:
                self.episode = _Episode(self.rng.uniform(2.0, 4.0), self.rng.uniform(20, 90))
            elif draw < (self.spike_probability + self.trough_probability) * dt:
                self.episode = _Episode(self.rng.uniform(0.1, 0.4), self.rng.uniform(60, 240))
        return self.episode.factor if self.episode else 1.0

    def rate(self, t: float, dt: float = 1.0) -> float:
        cycle = 1 + self.amplitude * math.sin(2 * math.pi * t / self.period_seconds)
        factor = self._update_episode(dt)
        noisy = self.base_rps * cycle * factor * (1 + self.rng.gauss(0, self.noise))
        return min(self.max_rps, max(0.0, noisy))


def pick_request(rng: random.Random) -> tuple[str, str, Optional[dict]]:
    """80 % lectures, 15 % écritures, 5 % health checks."""
    draw = rng.random()
    if draw < 0.80:
        return "GET", "/items?limit=20", None
    if draw < 0.95:
        return "POST", "/items", {"name": f"item-{rng.randrange(1_000_000)}"}
    return "GET", "/health", None


def send(base_url: str, method: str, path: str, body: Optional[dict]) -> str:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        base_url + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return str(response.status)
    except urllib.error.HTTPError as exc:
        return str(exc.code)
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        return "unreachable"


def main() -> None:
    base_url = os.environ.get("LAB_API_URL", "http://lab-api:8000").rstrip("/")
    seed = os.environ.get("LOAD_SEED") or None
    rng = random.Random(seed)
    shaper = TrafficShaper(
        rng,
        base_rps=float(os.environ.get("LOAD_BASE_RPS", "4")),
        period_seconds=float(os.environ.get("LOAD_PERIOD_SECONDS", "900")),
        max_rps=float(os.environ.get("LOAD_MAX_RPS", "20")),
    )
    workers = int(os.environ.get("LOAD_WORKERS", "8"))
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    results: Counter = Counter()
    results_lock = threading.Lock()

    def fire(method: str, path: str, body: Optional[dict]) -> None:
        outcome = send(base_url, method, path, body)
        with results_lock:
            results[outcome] += 1

    logger.info("Trafic vers %s (base %.1f req/s, seed=%s).", base_url, shaper.base_rps, seed)
    started = time.monotonic()
    last_report = started
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while not stop.is_set():
            second_start = time.monotonic()
            rps = shaper.rate(second_start - started)
            count = int(rps) + (1 if rng.random() < rps - int(rps) else 0)
            for i in range(count):
                pool.submit(fire, *pick_request(rng))
                if stop.wait(1.0 / max(count, 1)):
                    break
            if count == 0:
                stop.wait(1.0)
            if time.monotonic() - last_report >= 60:
                with results_lock:
                    summary = dict(results)
                    results.clear()
                logger.info("Dernière minute : cible %.1f req/s, réponses %s", rps, summary)
                last_report = time.monotonic()
    logger.info("Arrêt du générateur de charge.")


if __name__ == "__main__":
    main()

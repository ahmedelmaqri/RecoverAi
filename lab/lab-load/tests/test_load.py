"""Tests du profil de trafic de lab-load (aucun réseau)."""
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from load import TrafficShaper, pick_request  # noqa: E402


def simulate(seed: int, seconds: int = 3 * 3600) -> list[float]:
    shaper = TrafficShaper(random.Random(seed))
    return [shaper.rate(t) for t in range(seconds)]


def test_rate_stays_within_bounds():
    rates = simulate(seed=1)
    assert min(rates) >= 0
    assert max(rates) <= 20


def test_traffic_is_not_flat():
    rates = simulate(seed=2)
    # Moyenne proche de la base, mais une vraie variabilité (cycle, bruit, épisodes).
    assert 3 < statistics.mean(rates) < 6
    assert statistics.pstdev(rates) > 1


def test_spikes_and_troughs_happen():
    shaper = TrafficShaper(random.Random(3))
    factors = []
    for t in range(3 * 3600):
        shaper.rate(t)
        factors.append(shaper.episode.factor if shaper.episode else 1.0)
    assert max(factors) >= 2.0  # au moins un pic
    assert min(factors) <= 0.4  # au moins un creux


def test_same_seed_gives_same_traffic():
    assert simulate(seed=42, seconds=600) == simulate(seed=42, seconds=600)


def test_request_mix():
    rng = random.Random(0)
    counts = Counter(pick_request(rng)[:2] for _ in range(10_000))
    assert 0.75 < counts[("GET", "/items?limit=20")] / 10_000 < 0.85
    assert 0.10 < counts[("POST", "/items")] / 10_000 < 0.20
    assert 0.02 < counts[("GET", "/health")] / 10_000 < 0.08

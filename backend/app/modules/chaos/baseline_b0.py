"""Baseline B0 (cahier §7.2, hypothèse H3) : les mêmes pannes, réparées seulement par « restart: always ».

    docker compose -p recoverai-lab-b0 -f lab/docker-compose.yml -f lab/docker-compose.b0.yml up -d --build
    docker compose run --rm --no-deps -e CHAOS_LAB_COMPOSE_PROJECT=recoverai-lab-b0 \\
        -e CHAOS_LAB_API_URL=http://host.docker.internal:18081 chaos-worker \\
        python -m app.modules.chaos.baseline_b0 --per-scenario 5 --seed 71 --out data/results/b0_seed71.json

Même graine que la campagne de RecoverAI : mêmes pannes, même ordre, mêmes intensités.
Ce script provoque et observe, il ne répare jamais pendant la mesure.

Équité de la comparaison :
- le plantage de lab-api vient de l'intérieur du conteneur. Docker prend `docker kill`
  pour un arrêt volontaire et ne relancerait rien, ce qui désavantagerait B0 ;
- « rétabli » demande le même nombre de contrôles réussis d'affilée, au même rythme, que
  SERVICE_RECOVERED ;
- la panne DEPENDENCY_DB_DOWN reste celle du catalogue, un arrêt de lab-db (`docker stop`).
  Le cas où PostgreSQL plante de lui-même, que « restart: always » peut réparer, est mesuré
  à part (--db-crash) et n'entre pas dans le total.
"""
import argparse
import json
import logging
import statistics
from pathlib import Path
from typing import Any, Optional

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.integrations.docker.chaos import SdkChaosActuator
from app.modules.chaos import catalog
from app.modules.chaos.lab_client import HttpLabFaultClient
from app.modules.chaos.service import WAIT_REMEDIATION_SECONDS, Clock, plan_campaign

logger = logging.getLogger("recoverai.chaos.b0")

DB_CRASH = "db_crash"
DB_CRASH_LABEL = "DEPENDENCY_DB_CRASH"
SERVICES = (catalog.DB_SERVICE, catalog.API_SERVICE)
# La panne HTTP dure plus longtemps que l'observation : elle ne peut pas passer pour une réparation.
FAULT_MARGIN_SECONDS = 60.0


def _inject(code: str, params: dict[str, Any], actuator, lab, ids: dict[str, str], duration: float) -> None:
    if code == DB_CRASH:
        actuator.crash_postgres(ids[catalog.DB_SERVICE])
        return
    method = catalog.SCENARIOS_BY_CODE[code].method
    if method == catalog.DOCKER_KILL:
        lab.crash()
    elif method == catalog.DOCKER_STOP:
        actuator.stop(ids[catalog.DB_SERVICE])
    elif method == catalog.LAB_CPU:
        lab.start_cpu(params["workers"], duration)
    elif method == catalog.LAB_MEMORY:
        lab.start_memory(params["mb_per_step"], params["step_seconds"], duration)
    else:
        lab.start_errors(params["error_rate"], duration)


def _service_ok(actuator, lab, ids: dict[str, str]) -> bool:
    """Conteneurs en marche, base joignable (/health) et plus aucune panne active dans lab-api."""
    if any(actuator.inspect(docker_id)["state"] != "running" for docker_id in ids.values()):
        return False
    return lab.healthy() and lab.active_faults() == []


def measure(code: str, seed: Optional[int], actuator, lab, clock: Clock) -> dict[str, Any]:
    """Provoque une panne et observe, sans intervenir, si Docker seul rétablit le service."""
    settings = get_settings()
    ids = {service: actuator.find(service) for service in SERVICES}
    params = catalog.draw_parameters(catalog.SCENARIOS_BY_CODE[code], seed)[1] if code != DB_CRASH else {}
    target = catalog.DB_SERVICE if code in (DB_CRASH, "db_down") else catalog.API_SERVICE
    before = actuator.inspect(ids[target])
    # Un plantage est trop bref pour être toujours vu entre deux contrôles : on exige la preuve du redémarrage.
    crashes = code in (DB_CRASH, "api_crash")

    started = clock.now()
    _inject(code, params, actuator, lab, ids, WAIT_REMEDIATION_SECONDS + FAULT_MARGIN_SECONDS)

    def elapsed() -> float:
        return (clock.now() - started).total_seconds()

    streak, back, recovered = 0, None, None
    while elapsed() < WAIT_REMEDIATION_SECONDS:
        ok = _service_ok(actuator, lab, ids)
        if ok and crashes:
            ok = actuator.inspect(ids[target])["started_at"] != before["started_at"]
        if ok:
            streak += 1
            back = back if back is not None else round(elapsed(), 1)
        else:
            streak, back = 0, None
        if streak >= settings.remediation_verify_successes:
            recovered = round(elapsed(), 1)
            break
        clock.sleep(settings.remediation_verify_poll_seconds)

    after = actuator.inspect(ids[target])
    return {
        "scenario": code,
        "label": DB_CRASH_LABEL if code == DB_CRASH else catalog.SCENARIOS_BY_CODE[code].label,
        "seed": seed,
        "parameters": params,
        "started_at": started.isoformat(),
        "restarted_by_docker": after["restarts"] > before["restarts"],
        "recovered": recovered is not None,
        "service_back_seconds": back if recovered is not None else None,
        "mttr_seconds": recovered,
    }


def restore(actuator, lab, clock: Clock) -> bool:
    """Remet le lab en état après la mesure, avant la panne suivante."""
    ids = {service: actuator.find(service) for service in SERVICES}
    for docker_id in ids.values():
        if actuator.inspect(docker_id)["state"] == "exited":
            actuator.start(docker_id)
    waited = 0.0
    while waited <= get_settings().chaos_recovery_timeout_seconds:
        try:
            lab.reset()
        except Exception as exc:  # noqa: BLE001 - lab-api redémarre peut-être : on réessaie
            logger.info("B0 : reset non confirmé (%s).", exc)
        if _service_ok(actuator, lab, ids):
            return True
        clock.sleep(3.0)
        waited += 3.0
    return False


def summarize(faults: list[dict[str, Any]]) -> dict[str, Any]:
    def block(items: list[dict[str, Any]]) -> dict[str, Any]:
        times = [f["mttr_seconds"] for f in items if f["recovered"]]
        return {
            "faults": len(items),
            "recovered": len(times),
            "not_recovered": len(items) - len(times),
            "mttr_mean_seconds": round(statistics.fmean(times), 1) if times else None,
            "mttr_min_seconds": min(times) if times else None,
            "mttr_max_seconds": max(times) if times else None,
        }

    in_protocol = [f for f in faults if f["label"] in catalog.FAULT_LABELS]
    summary = {label: block([f for f in in_protocol if f["label"] == label]) for label in catalog.FAULT_LABELS}
    summary["TOTAL"] = block(in_protocol)
    extra = [f for f in faults if f["label"] == DB_CRASH_LABEL]
    if extra:
        summary[DB_CRASH_LABEL] = block(extra)
    return summary


def run(
    actuator, lab, per_scenario: int, seed: int, db_crash: int = 0, pause: float = 40.0,
    scenarios: Optional[list[str]] = None, out: Optional[Path] = None, clock: Optional[Clock] = None,
) -> dict[str, Any]:
    clock = clock or Clock()
    for service in SERVICES:
        policy = actuator.inspect(actuator.find(service))["restart_policy"]
        if policy != "always":
            raise SystemExit(f"{service} n'est pas en « restart: always » ({policy!r}) : ce n'est pas la baseline B0.")
    steps = [(code, run_seed) for code, run_seed, _ in plan_campaign(per_scenario, seed, codes=scenarios).steps]
    steps += [(DB_CRASH, None)] * db_crash
    result: dict[str, Any] = {
        "baseline": "B0", "policy": "restart: always", "seed": seed, "per_scenario": per_scenario,
        "window_seconds": WAIT_REMEDIATION_SECONDS, "complete": False, "summary": {}, "faults": [],
    }
    if not restore(actuator, lab, clock):
        raise SystemExit("Le lab B0 n'est pas sain : campagne annulée.")
    for index, (code, run_seed) in enumerate(steps, start=1):
        fault = measure(code, run_seed, actuator, lab, clock)
        result["faults"].append(fault)
        result["summary"] = summarize(result["faults"])
        result["complete"] = index == len(steps)
        outcome = f"rétabli en {fault['mttr_seconds']} s" if fault["recovered"] else "non rétabli"
        logger.info("B0 %s/%s : %s, %s.", index, len(steps), code, outcome)
        if out:  # écrit après chaque panne : une interruption ne perd rien
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        if not restore(actuator, lab, clock):
            raise SystemExit(f"Le lab B0 n'est pas redevenu sain après {code} : campagne arrêtée.")
        if index < len(steps):
            clock.sleep(pause)  # laisse aussi retomber le délai de relance progressif de Docker
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Baseline B0 : « restart: always » sans RecoverAI")
    parser.add_argument("--per-scenario", type=int, default=5)
    parser.add_argument("--seed", type=int, required=True, help="Graine de la campagne RecoverAI à comparer")
    parser.add_argument("--db-crash", type=int, default=0, help="Plantages de PostgreSQL en plus, hors total")
    parser.add_argument("--pause", type=float, default=40.0, help="Pause entre deux pannes (s)")
    parser.add_argument("--scenarios", nargs="*", help="Codes des scénarios (tous par défaut)")
    parser.add_argument("--out", type=Path, required=True, help="Fichier JSON de sortie")
    args = parser.parse_args(argv)
    setup_logging()
    if get_settings().chaos_lab_compose_project == "recoverai-lab":
        raise SystemExit("B0 se mesure sur un lab séparé : définissez CHAOS_LAB_COMPOSE_PROJECT=recoverai-lab-b0.")
    actuator, lab = SdkChaosActuator(), HttpLabFaultClient()
    try:
        run(actuator, lab, args.per_scenario, args.seed, args.db_crash, args.pause, args.scenarios, args.out)
    finally:
        actuator.close()
        lab.close()


if __name__ == "__main__":
    main()

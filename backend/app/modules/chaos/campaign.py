"""Campagne automatique de pannes étiquetées (cahier §7.3), à lancer dans le worker de chaos :

    docker compose exec chaos-worker python -m app.modules.chaos.campaign --per-scenario 15 --seed 42

Chaque panne est suivie d'une pause tirée au hasard : ces pauses, sous la charge
variable de lab-load, forment les périodes de fonctionnement normal du jeu de données.
"""
import argparse
import logging

from app.core.logging import setup_logging
from app.database import SessionLocal
from app.integrations.docker.chaos import SdkChaosActuator
from app.modules.chaos.lab_client import HttpLabFaultClient
from app.modules.chaos.service import plan_campaign, run_campaign

logger = logging.getLogger("recoverai.chaos.campaign")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Campagne de pannes du Chaos Lab")
    parser.add_argument("--per-scenario", type=int, default=15, help="Pannes par scénario (cahier : 15 minimum)")
    parser.add_argument("--seed", type=int, required=True, help="Graine de la campagne (enregistrée)")
    parser.add_argument("--cooldown-min", type=float, default=240.0, help="Pause minimale après une panne (s)")
    parser.add_argument("--cooldown-max", type=float, default=360.0, help="Pause maximale après une panne (s)")
    parser.add_argument("--baseline", type=float, default=0.0, help="Fonctionnement normal avant la 1re panne (s)")
    parser.add_argument("--scenarios", nargs="*", help="Codes des scénarios (tous par défaut)")
    parser.add_argument(
        "--wait-remediation", action="store_true",
        help="Garde chaque panne jusqu'à son rétablissement par RecoverAI (mesure du MTTR, exclu du jeu de données)",
    )
    parser.add_argument("--name", help="Nom de la campagne")
    args = parser.parse_args(argv)

    setup_logging()
    plan = plan_campaign(
        args.per_scenario, args.seed, (args.cooldown_min, args.cooldown_max), args.scenarios, args.name
    )
    logger.info("Campagne %s : %s pannes (graine %s).", plan.name, len(plan.steps), plan.seed)
    actuator, lab = SdkChaosActuator(), HttpLabFaultClient()
    try:
        with SessionLocal() as db:
            runs = run_campaign(db, plan, actuator, lab, initial_baseline_seconds=args.baseline, wait_remediation=args.wait_remediation)
    finally:
        actuator.close()
        lab.close()
    failed = [r.id for r in runs if r.status != "completed"]
    logger.info("Campagne %s terminée : %s pannes, échecs : %s.", plan.name, len(runs), failed or "aucun")


if __name__ == "__main__":
    main()

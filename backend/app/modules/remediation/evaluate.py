"""Mesure du rétablissement par RecoverAI (cahier §7.5, hypothèse H3, côté RecoverAI) :

    docker compose exec backend python -m app.modules.remediation.evaluate --campaign <nom>

Pour chaque panne d'une campagne lancée avec --wait-remediation : cause trouvée,
service rétabli ou non, et MTTR = du début de la panne à SERVICE_RECOVERED. Les
pannes non rétablies sont exclues du MTTR et comptées à part. La comparaison avec
B0 (« restart: always ») demande une campagne séparée, sans RecoverAI.
"""
import argparse
import json
import statistics
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.database.models import ChaosRun, Diagnosis, Incident, RemediationExecution
from app.modules.chaos.catalog import FAULT_LABELS
from app.modules.remediation import statuses as S
from app.modules.remediation.service import _utc


# L'alerte porte l'heure de début de la collecte, qui peut précéder de peu la panne qu'elle a vue.
COLLECTION_MARGIN = timedelta(seconds=10)


def fault_outcome(db: Session, run: ChaosRun) -> dict:
    start, end = _utc(run.fault_started_at), _utc(run.fault_ended_at)
    incidents = [
        i
        for i in db.execute(
            select(Incident).where(Incident.application_id == run.container.application_id).order_by(Incident.id)
        ).scalars()
        if start - COLLECTION_MARGIN <= _utc(i.detected_at) <= end
    ]
    ids = [i.id for i in incidents]
    diagnoses = db.execute(
        select(Diagnosis).where(Diagnosis.incident_id.in_(ids)).order_by(Diagnosis.id)
    ).scalars().all()
    executions = db.execute(
        select(RemediationExecution).where(RemediationExecution.incident_id.in_(ids)).order_by(RemediationExecution.id)
    ).scalars().all()
    recovered = next((e for e in executions if e.status == S.SERVICE_RECOVERED and _utc(e.recovered_at) <= end), None)
    return {
        "run_id": run.id,
        "scenario": run.scenario.code,
        "label": run.label,
        "seed": run.seed,
        "parameters": {k: v for k, v in run.parameters.items() if k != "wait_remediation"},
        "mttd_seconds": max(0.0, round((_utc(incidents[0].detected_at) - start).total_seconds(), 1)) if incidents else None,
        "cause": diagnoses[0].cause if diagnoses else None,
        "cause_correct": bool(diagnoses) and diagnoses[0].cause == run.label,
        "actions": [
            {"action": e.action.code, "container": e.container.service_name, "origin": e.origin, "status": e.status}
            for e in executions
        ],
        "recovered": recovered is not None,
        "mttr_seconds": round((_utc(recovered.recovered_at) - start).total_seconds(), 1) if recovered else None,
    }


def summarize(outcomes: list[dict]) -> dict:
    def block(items: list[dict]) -> dict:
        times = [o["mttr_seconds"] for o in items if o["recovered"]]
        return {
            "faults": len(items),
            "cause_correct": sum(o["cause_correct"] for o in items),
            "recovered": len(times),
            "not_recovered": len(items) - len(times),
            "mttr_mean_seconds": round(statistics.fmean(times), 1) if times else None,
            "mttr_min_seconds": min(times) if times else None,
            "mttr_max_seconds": max(times) if times else None,
        }

    result = {label: block([o for o in outcomes if o["label"] == label]) for label in FAULT_LABELS}
    result["TOTAL"] = block(outcomes)
    return result


def run(db: Session, campaign: str) -> dict:
    runs = [
        r
        for r in db.execute(select(ChaosRun).where(ChaosRun.campaign == campaign).order_by(ChaosRun.id)).scalars()
        if (r.parameters or {}).get("wait_remediation")
    ]
    completed = [r for r in runs if r.status == "completed" and r.fault_started_at and r.fault_ended_at]
    if not completed:
        raise SystemExit(f"Aucune panne terminée avec --wait-remediation dans la campagne {campaign!r}.")
    outcomes = [fault_outcome(db, r) for r in completed]
    windows = {r.duration_seconds for r in completed}
    return {
        "campaign": campaign,
        "complete": len(completed) == len(runs),
        "window_seconds": windows.pop() if len(windows) == 1 else None,
        "summary": summarize(outcomes),
        "faults": outcomes,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="MTTR et taux de rétablissement de RecoverAI")
    parser.add_argument("--campaign", required=True)
    parser.add_argument("--out", help="Fichier JSON de sortie")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        results = run(db, args.campaign)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print("| Panne | Injectées | Cause juste | Rétablies | MTTR moyen (s) | min – max (s) |\n|---|---|---|---|---|---|")
    for label, b in results["summary"].items():
        span = f"{b['mttr_min_seconds']} – {b['mttr_max_seconds']}" if b["recovered"] else "—"
        print(f"| {label} | {b['faults']} | {b['cause_correct']} | {b['recovered']} | {b['mttr_mean_seconds'] or '—'} | {span} |")


if __name__ == "__main__":
    main()

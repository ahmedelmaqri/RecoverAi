"""Export du jeu de données étiqueté en CSV (cahier §6.2, §7.3), avec ses métadonnées :

    docker compose exec backend python -m app.modules.ml.dataset --out data/dataset.csv

Produit :
- `dataset.csv` : une ligne par fenêtre de 2 min (diagnostic) ;
- `dataset.samples.csv`, `dataset.checks.csv` : la série brute des mesures du lab,
  pour rejouer la détection hors ligne (évaluation H1, par événement) ;
- `dataset.faults.csv` : les pannes injectées (vérité terrain) ;
- `dataset.meta.json` : date, version du code, graines, effectifs par classe et
  contrôle des minimums du cahier (15 pannes par classe, 6 h de fonctionnement normal).
"""
import argparse
import csv
import json
import os
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.database import SessionLocal
from app.database.models import (
    Application, AuditLog, ChaosRun, Container, HealthCheckResult, MetricSample,
    RemediationAction, RemediationExecution,
)
from app.modules.chaos import catalog
from app.modules.ml import features as F
from app.modules.remediation import catalog as actions

MIN_FAULTS_PER_CLASS = 15
MIN_NORMAL_HOURS = 6.0


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _sample(row: MetricSample) -> F.Sample:
    return F.Sample(
        t=_utc(row.collected_at),
        status=row.status,
        state=row.state,
        restart_count=row.restart_count,
        exit_code=row.exit_code,
        oom_killed=row.oom_killed,
        cpu=row.cpu_percent,
        mem_pct=row.memory_percent,
        log_error=row.log_error_count,
        log_exception=row.log_exception_count,
        log_connection_refused=row.log_connection_refused_count,
        log_timeout=row.log_timeout_count,
    )


def _check(row: HealthCheckResult) -> F.Check:
    deps = row.dependencies or {}
    return F.Check(
        t=_utc(row.checked_at),
        success=row.success,
        status_code=row.status_code,
        latency_ms=row.latency_ms,
        dependency_down=any(str(v).lower() != "up" for v in deps.values()),
    )


def _usable(run: ChaosRun) -> bool:
    return run.status == "completed" and not (run.parameters or {}).get("wait_remediation")


def _interventions(db: Session, application_id: int) -> dict[int, tuple[datetime, Optional[datetime]]]:
    """Première modification réelle de la cible pendant chaque injection.

    Une demande, une approbation ou une sonde ne change pas le conteneur.
    Dès l'exécution, la panne injectée n'est plus garantie, même si la
    vérification de la réparation échoue ensuite.
    """
    executed = RemediationExecution.executed_at
    query = (
        select(ChaosRun.id, func.min(executed), func.min(RemediationExecution.recovered_at))
        .select_from(ChaosRun)
        .join(ChaosRun.container)
        .join(RemediationExecution, RemediationExecution.container_id == ChaosRun.container_id)
        .join(RemediationExecution.action)
        .where(
            Container.application_id == application_id,
            executed.between(ChaosRun.fault_started_at, ChaosRun.fault_ended_at),
            RemediationAction.code.in_((actions.START, actions.RESTART, actions.STOP)),
        )
        .group_by(ChaosRun.id)
    )
    return {run_id: (_utc(t), _utc(recovered)) for run_id, t, recovered in db.execute(query)}


def _fault(
    run: ChaosRun, intervention_at: Optional[datetime] = None, service_recovered_at: Optional[datetime] = None,
) -> Optional[F.Fault]:
    if run.fault_started_at is None:
        return None
    return F.Fault(
        run_id=run.id,
        label=run.label,
        scenario_code=run.scenario.code,
        start=_utc(run.fault_started_at),
        end=_utc(run.fault_ended_at),
        recovered=_utc(run.recovered_at),
        intervention_at=intervention_at,
        service_recovered_at=service_recovered_at,
        completed=_usable(run),
    )


class LabUnavailable(Exception):
    """Impossible de sélectionner un jeu de mesures de laboratoire sans ambiguïté."""


def load_lab(
    db: Session, *, preview: bool = False,
) -> tuple[list[F.Sample], list[F.Sample], list[F.Check], list[F.Fault], list[ChaosRun]]:
    labs = list(db.scalars(select(Application.id).where(
        Application.compose_project == get_settings().chaos_lab_compose_project
    )))
    if not labs:
        raise LabUnavailable("Le laboratoire Docker n’a pas encore été découvert.")
    if len(labs) != 1:
        raise LabUnavailable("Plusieurs applications correspondent au laboratoire. Vérifiez la découverte Docker.")
    containers = list(db.scalars(select(Container).where(Container.application_id == labs[0]).order_by(Container.id)))
    by_service = {c.service_name: c for c in containers}
    api, lab_db = by_service.get(catalog.API_SERVICE), by_service.get(catalog.DB_SERVICE)
    if api is None:
        raise LabUnavailable("Conteneur lab-api introuvable dans l'application de laboratoire.")
    runs = list(db.scalars(
        select(ChaosRun).join(ChaosRun.container).where(Container.application_id == labs[0])
        .options(selectinload(ChaosRun.scenario)).order_by(ChaosRun.id)
    ))

    def samples(container: Optional[Container]) -> list[F.Sample]:
        if container is None:
            return []
        if preview:
            points = db.execute(select(MetricSample.collected_at, MetricSample.state, MetricSample.status)
                                .where(MetricSample.container_id == container.id))
            return [F.Sample(t=_utc(t), state=state, status=status) for t, state, status in points]
        rows = db.scalars(select(MetricSample).where(MetricSample.container_id == container.id))
        return [_sample(r) for r in rows]

    checks = [] if preview else db.scalars(select(HealthCheckResult).where(HealthCheckResult.container_id == api.id))
    interventions = _interventions(db, labs[0])
    faults = []
    for run in runs:
        action_at, recovery_at = interventions.get(run.id, (None, None))
        fault = _fault(run, action_at, recovery_at)
        if fault is not None:
            faults.append(fault)
    return samples(api), samples(lab_db), [_check(c) for c in checks], faults, runs


def _git_commit() -> str:
    if os.environ.get("GIT_COMMIT"):
        return os.environ["GIT_COMMIT"]
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


SAMPLE_COLUMNS = [
    "container", "t", "status", "state", "health", "restart_count", "exit_code", "oom_killed",
    "cpu_percent", "memory_percent", "log_error_count", "log_exception_count",
    "log_connection_refused_count", "log_timeout_count",
]
CHECK_COLUMNS = ["t", "url", "success", "status_code", "latency_ms", "dependencies", "error"]
FAULT_COLUMNS = [
    "run_id", "label", "scenario_code", "start", "end", "recovered", "completed", "seed", "campaign",
    "intervention_at", "service_recovered_at",
]


def _write_csv(path: Path, columns: list[str], rows) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def sibling(csv_path: Path, suffix: str) -> Path:
    """dataset.csv → dataset<suffix> (ex. dataset.faults.csv), même si le nom contient des points."""
    name = csv_path.name[:-4] if csv_path.name.endswith(".csv") else csv_path.name
    return csv_path.parent / f"{name}{suffix}"


def _iso(value: Optional[datetime]) -> Optional[str]:
    return _utc(value).isoformat() if value else None


def export_raw(db: Session, csv_path: Path, runs: list[ChaosRun], faults: list[F.Fault]) -> None:
    """Série brute de lab-api / lab-db et pannes, pour rejouer les détecteurs hors ligne."""
    by_run = {f.run_id: f for f in faults}
    application_id = runs[0].container.application_id
    containers = {
        c.id: c.service_name
        for c in db.execute(select(Container).where(Container.application_id == application_id)).scalars()
        if c.service_name in (catalog.API_SERVICE, catalog.DB_SERVICE)
    }
    samples = db.execute(
        select(MetricSample).where(MetricSample.container_id.in_(containers)).order_by(MetricSample.collected_at)
    ).scalars()
    _write_csv(
        sibling(csv_path, ".samples.csv"),
        SAMPLE_COLUMNS,
        (
            {"container": containers[s.container_id], "t": _iso(s.collected_at),
             **{c: getattr(s, c) for c in SAMPLE_COLUMNS[2:]}}
            for s in samples
        ),
    )
    api_id = next(i for i, name in containers.items() if name == catalog.API_SERVICE)
    checks = db.execute(
        select(HealthCheckResult).where(HealthCheckResult.container_id == api_id).order_by(HealthCheckResult.checked_at)
    ).scalars()
    _write_csv(
        sibling(csv_path, ".checks.csv"),
        CHECK_COLUMNS,
        (
            {"t": _iso(c.checked_at), "url": c.url, "success": c.success, "status_code": c.status_code,
             "latency_ms": c.latency_ms, "dependencies": json.dumps(c.dependencies) if c.dependencies else "",
             "error": c.error}
            for c in checks
        ),
    )
    _write_csv(
        sibling(csv_path, ".faults.csv"),
        FAULT_COLUMNS,
        (
            {"run_id": r.id, "label": r.label, "scenario_code": r.scenario.code, "start": _iso(r.fault_started_at),
             "end": _iso(r.fault_ended_at), "recovered": _iso(r.recovered_at),
             "intervention_at": _iso(by_run[r.id].intervention_at),
             "service_recovered_at": _iso(by_run[r.id].service_recovered_at),
             "completed": _usable(r), "seed": r.seed, "campaign": r.campaign}
            for r in runs
            if r.fault_started_at is not None
        ),
    )


def collection_history(db: Session) -> list[dict]:
    """Conserver la cadence de chaque période pour ne pas réévaluer le passé au nouveau rythme."""
    entries = db.scalars(select(AuditLog).where(AuditLog.action == "settings.updated").order_by(AuditLog.id))
    return [
        {"at": _iso(e.created_at), "before": e.details["previous_interval_seconds"],
         "after": e.details["collection_interval_seconds"]}
        for e in entries if "previous_interval_seconds" in e.details
    ]


def summarize(rows: list[dict], runs: list[ChaosRun], history: Optional[list[dict]] = None) -> dict:
    from app.modules.ml.detection_eval import interval_at

    interval = get_settings().collection_interval_seconds
    # Plusieurs fenêtres d'une panne comptent une fois, une panne sans fenêtre ne compte pas.
    eligible = {(r.id, r.label) for r in runs if _usable(r)}
    exported = {(row["run_id"], row["label"]) for row in rows if row["label"] != F_NORMAL}
    faults_per_class = Counter(label for _, label in eligible & exported)
    normal_seconds = sum(
        interval_at(datetime.fromisoformat(r["window_end"]), history, interval) if history else interval
        for r in rows if r["label"] == F_NORMAL
    )
    normal_hours = normal_seconds / 3600
    return {
        "rows": len(rows),
        "rows_per_label": dict(sorted(Counter(r["label"] for r in rows).items())),
        "faults_per_label": {label: faults_per_class.get(label, 0) for label in catalog.FAULT_LABELS},
        "failed_runs": [r.id for r in runs if r.status != "completed"],
        "normal_hours": round(normal_hours, 2),
        "normal_seconds": normal_seconds,
        "campaigns": sorted({r.campaign for r in runs if r.campaign}),
        "run_seeds": {r.id: r.seed for r in runs},
        "meets_minimums": {
            "faults_per_class": all(faults_per_class.get(l, 0) >= MIN_FAULTS_PER_CLASS for l in catalog.FAULT_LABELS),
            "normal_hours": normal_hours >= MIN_NORMAL_HOURS,
        },
    }


F_NORMAL = catalog.NORMAL


def export(db: Session, out: Path) -> dict:
    api, lab_db, checks, faults, runs = load_lab(db)
    if not runs:
        raise LabUnavailable("Aucune panne injectée : lancez d'abord une campagne du Chaos Lab.")
    rows = F.build_rows(api, lab_db, checks, faults)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=F.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    export_raw(db, out, runs, faults)
    settings = get_settings()
    history = collection_history(db)
    meta = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "code_version": settings.app_version,
        "git_commit": _git_commit(),
        "collection_interval_seconds": history[-1]["after"] if history else settings.collection_interval_seconds,
        "collection_history": history,
        "window_seconds": F.WINDOW.total_seconds(),
        "baseline_minutes": F.BASELINE.total_seconds() / 60,
        "onset_seconds": F.ONSET.total_seconds(),
        "settle_seconds": F.SETTLE.total_seconds(),
        "features": F.FEATURES,
        **summarize(rows, runs, history),
    }
    sibling(out, ".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Export du jeu de données étiqueté")
    parser.add_argument("--out", default="data/dataset.csv")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        try:
            meta = export(db, Path(args.out))
        except LabUnavailable as exc:
            raise SystemExit(str(exc)) from exc
    print(json.dumps({k: meta[k] for k in ("rows", "rows_per_label", "faults_per_label", "normal_hours", "meets_minimums")}, indent=2))


if __name__ == "__main__":
    main()

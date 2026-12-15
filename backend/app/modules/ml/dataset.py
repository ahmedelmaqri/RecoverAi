"""Export du jeu de données étiqueté en CSV (cahier §6.2, §7.3), avec ses métadonnées :

    docker compose exec backend python -m app.modules.ml.dataset --out data/dataset.csv

Produit `dataset.csv` (une ligne par fenêtre de 2 min) et `dataset.meta.json`
(date, version du code, graines des campagnes, effectifs par classe, contrôle des
minimums du cahier : 15 pannes par classe et 6 h de fonctionnement normal).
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

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database import SessionLocal
from app.database.models import ChaosRun, Container, HealthCheckResult, MetricSample
from app.modules.chaos import catalog
from app.modules.ml import features as F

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


def _fault(run: ChaosRun) -> Optional[F.Fault]:
    if run.fault_started_at is None:
        return None
    return F.Fault(
        run_id=run.id,
        label=run.label,
        scenario_code=run.scenario.code,
        start=_utc(run.fault_started_at),
        end=_utc(run.fault_ended_at),
        recovered=_utc(run.recovered_at),
        completed=run.status == "completed",
    )


def load_lab(db: Session) -> tuple[list[F.Sample], list[F.Sample], list[F.Check], list[F.Fault], list[ChaosRun]]:
    runs = list(db.execute(select(ChaosRun).order_by(ChaosRun.id)).scalars())
    if not runs:
        raise SystemExit("Aucune panne injectée : lancez d'abord une campagne du Chaos Lab.")
    application_id = runs[0].container.application_id
    containers = db.execute(select(Container).where(Container.application_id == application_id)).scalars()
    by_service = {c.service_name: c for c in containers}
    api, lab_db = by_service.get(catalog.API_SERVICE), by_service.get(catalog.DB_SERVICE)
    if api is None:
        raise SystemExit("Conteneur lab-api introuvable dans l'application de laboratoire.")

    def samples(container: Optional[Container]) -> list[F.Sample]:
        if container is None:
            return []
        rows = db.execute(select(MetricSample).where(MetricSample.container_id == container.id)).scalars()
        return [_sample(r) for r in rows]

    checks = db.execute(select(HealthCheckResult).where(HealthCheckResult.container_id == api.id)).scalars()
    faults = [f for f in (_fault(r) for r in runs) if f is not None]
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


def summarize(rows: list[dict], runs: list[ChaosRun]) -> dict:
    interval = get_settings().collection_interval_seconds
    completed = [r for r in runs if r.status == "completed"]
    faults_per_class = Counter(r.label for r in completed)
    normal_hours = round(sum(1 for r in rows if r["label"] == F_NORMAL) * interval / 3600, 2)
    return {
        "rows": len(rows),
        "rows_per_label": dict(sorted(Counter(r["label"] for r in rows).items())),
        "faults_per_label": {label: faults_per_class.get(label, 0) for label in catalog.FAULT_LABELS},
        "failed_runs": [r.id for r in runs if r.status != "completed"],
        "normal_hours": normal_hours,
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
    rows = F.build_rows(api, lab_db, checks, faults)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=F.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    settings = get_settings()
    meta = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "code_version": settings.app_version,
        "git_commit": _git_commit(),
        "collection_interval_seconds": settings.collection_interval_seconds,
        "window_seconds": F.WINDOW.total_seconds(),
        "baseline_minutes": F.BASELINE.total_seconds() / 60,
        "onset_seconds": F.ONSET.total_seconds(),
        "settle_seconds": F.SETTLE.total_seconds(),
        "features": F.FEATURES,
        **summarize(rows, runs),
    }
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Export du jeu de données étiqueté")
    parser.add_argument("--out", default="data/dataset.csv")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        meta = export(db, Path(args.out))
    print(json.dumps({k: meta[k] for k in ("rows", "rows_per_label", "faults_per_label", "normal_hours", "meets_minimums")}, indent=2))


if __name__ == "__main__":
    main()

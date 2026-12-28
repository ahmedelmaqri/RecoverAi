"""Modèle configuré et données étiquetées du laboratoire. Aucun entraînement à la consultation."""
import csv
from collections import Counter
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from typing import Annotated, Iterator, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictException
from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import User
from app.modules.audit import service as audit
from app.modules.chaos import catalog
from app.modules.diagnosis import service as diagnosis
from app.modules.ml import dataset, features, split
from app.modules.settings.service import read_preferences

router = APIRouter(prefix="/ml", tags=["Machine Learning"])
Member = Annotated[User, Depends(require_operator_or_admin)]
DbSession = Annotated[Session, Depends(get_db)]


class ModelStatus(BaseModel):
    status: Literal["loaded", "missing", "unreadable"]
    version: str | None = None
    info: diagnosis.ModelInfo | None = None


@router.get("/model", summary="Vérifier le modèle configuré pour les diagnostics")
def model_status(_: Member) -> ModelStatus:
    # Même chargeur et même cache que le diagnostic. Aucun chemin fourni par le client.
    if not Path(get_settings().diagnosis_model_path).is_file():
        return ModelStatus(status="missing")
    model = diagnosis.load_model()
    if model is None:
        return ModelStatus(status="unreadable")
    return ModelStatus(status="loaded", version=model.version, info=model.info)


class DatasetOverview(BaseModel):
    message: str | None
    rows: int
    rows_per_label: dict[str, int]
    faults_per_label: dict[str, int]
    normal_seconds: int
    min_normal_seconds: int
    min_faults_per_class: int
    meets_minimums: dict[str, bool]
    excluded_runs: dict[str, int]
    window_seconds: int
    min_samples: int
    collection_interval_seconds: int
    split_preview: dict[str, int]
    last_window: datetime | None


@router.get("/dataset", summary="Évaluer les données disponibles pour le diagnostic")
def dataset_overview(db: DbSession, _: Member) -> DatasetOverview:
    message = None
    try:
        api, lab_db, checks, faults, runs = dataset.load_lab(db, preview=True)
        rows = features.build_rows(api, lab_db, checks, faults, include_features=False)
        if not api:
            message = "Aucune mesure de lab-api. Vérifiez que la surveillance du laboratoire est active."
        elif not rows:
            message = "Aucune fenêtre exploitable parmi les mesures disponibles."
    except dataset.LabUnavailable as exc:
        message, rows, runs = str(exc), [], []

    summary = dataset.summarize(rows, runs, dataset.collection_history(db))
    represented = {r["run_id"] for r in rows if r["run_id"] is not None}
    excluded = {"failed": 0, "unfinished": 0, "remediation": 0, "no_window": 0}
    for run in runs:
        if run.status == "failed":
            excluded["failed"] += 1
        elif run.status != "completed":
            excluded["unfinished"] += 1
        elif (run.parameters or {}).get("wait_remediation"):
            excluded["remediation"] += 1
        elif run.id not in represented:
            excluded["no_window"] += 1

    # Simulation par groupe, sans créer ni modifier le fichier de découpage figé.
    groups = {row["group"]: row["label"] for row in rows}
    counts = Counter(split.split_groups(groups, seed=42).values())
    return DatasetOverview(
        message=message, rows=len(rows),
        rows_per_label={label: summary["rows_per_label"].get(label, 0) for label in catalog.ALL_LABELS},
        faults_per_label=summary["faults_per_label"],
        normal_seconds=summary["normal_seconds"],
        min_normal_seconds=int(dataset.MIN_NORMAL_HOURS * 3600),
        min_faults_per_class=dataset.MIN_FAULTS_PER_CLASS,
        meets_minimums=summary["meets_minimums"],
        excluded_runs=excluded,
        window_seconds=int(features.WINDOW.total_seconds()),
        min_samples=features.MIN_WINDOW_SAMPLES,
        collection_interval_seconds=read_preferences(db).collection_interval_seconds,
        split_preview={name: counts[name] for name in (split.TRAIN, split.VALIDATION, split.TEST)},
        last_window=rows[-1]["window_end"] if rows else None,
    )


def _csv_chunks(rows: list[dict]) -> Iterator[str]:
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=features.COLUMNS)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
        if buffer.tell() >= 65536:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
    if buffer.tell():
        yield buffer.getvalue()


@router.get("/dataset.csv", response_class=StreamingResponse, summary="Exporter les fenêtres étiquetées du laboratoire")
def export_dataset(db: DbSession, admin: Annotated[User, Depends(require_admin)]) -> StreamingResponse:
    try:
        api, lab_db, checks, faults, runs = dataset.load_lab(db)
    except dataset.LabUnavailable as exc:
        raise ConflictException(str(exc)) from exc
    rows = features.build_rows(api, lab_db, checks, faults)
    if not rows:
        raise ConflictException("Aucune fenêtre exploitable à exporter.")
    filename = datetime.now(timezone.utc).strftime("recoverai-dataset-%Y%m%d-%H%M%S.csv")
    audit.record(db, "dataset.exported", admin, "dataset", None, rows=len(rows), filename=filename)
    db.commit()
    return StreamingResponse(_csv_chunks(rows), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Access-Control-Expose-Headers": "Content-Disposition",
        "Cache-Control": "no-store",
    })

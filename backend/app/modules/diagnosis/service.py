"""Diagnostic en ligne des incidents (cahier §5.7).

Après chaque collecte, chaque incident récent et non diagnostiqué est examiné :
1. on attend 30 s après la première alerte, pour que la panne soit visible dans
   la fenêtre de 2 min (même délai qu'à l'entraînement) ;
2. le Random Forest donne une cause et un score indicatif ;
3. une cause sûre ou un arrêt Docker confirmé en production permet de proposer une action ;
   sinon on réessaie à la collecte suivante, jusqu'au délai maximal ;
4. passé ce délai, le diagnostic est enregistré comme incertain et l'incident est
   confié à un humain.

Après une remédiation, la fenêtre de 2 min contient encore les mesures de la
panne réparée : on attend qu'elle soit propre avant de diagnostiquer un nouvel
incident, sinon RecoverAI pourrait réparer deux fois la même panne.
"""
import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import (
    Container,
    Diagnosis,
    HealthCheckResult,
    Incident,
    IncidentEvent,
    MetricSample,
    RemediationExecution,
)
from app.integrations.docker import DockerGateway
from app.modules.chaos.catalog import NORMAL
from app.modules.incidents import lifecycle
from app.modules.incidents.service import change_status
from app.modules.ml import dataset
from app.modules.ml import features as F
from app.modules.monitoring.collector import LOG_PATTERNS
from app.modules.monitoring.logs import safe_message
from app.modules.remediation import catalog, stops

logger = logging.getLogger("recoverai.diagnosis")

UNCERTAIN = "Cause incertaine — investigation manuelle recommandée"
MAX_LOG_LINES = 5
DIAGNOSABLE_STATUSES = (lifecycle.DETECTED, lifecycle.INVESTIGATING, lifecycle.REOPENED)

# Prend les caractéristiques d'une fenêtre, renvoie le résultat de ml.diagnosis.explain.
Predictor = Callable[[dict], dict]


@dataclass(frozen=True)
class ModelInfo:
    algorithm: str
    trees: int
    classes: list[str]
    features: list[str]
    seed: Optional[int]
    dataset: Optional[str]
    test_macro_f1: Optional[float]
    card_compatible: bool


@dataclass(frozen=True)
class LoadedModel:
    predict: Predictor
    version: str
    info: Optional[ModelInfo] = None


@lru_cache(maxsize=1)
def _load(path: str, modified: int, card_modified: Optional[int]) -> LoadedModel:
    import joblib

    from app.modules.ml.diagnosis import explain

    model = joblib.load(path)
    if getattr(model, "n_features_in_", None) != len(F.FEATURES):
        raise ValueError("le modèle n'a pas été entraîné avec les caractéristiques actuelles")
    classes = [str(label) for label in model.classes_]
    trees = len(model.estimators_)
    seed = model.random_state if type(model.random_state) is int else None
    metadata = {}
    if card_modified is not None:
        metadata = json.loads(Path(path).with_suffix(".json").read_text(encoding="utf-8"))
    params = metadata.get("params")
    compatible = (
        metadata.get("type") == type(model).__name__
        and metadata.get("features") == F.FEATURES
        and metadata.get("classes") == classes
        and isinstance(params, dict)
        and params.get("n_estimators") == trees
        and params.get("random_state") == seed
    )
    source = metadata.get("dataset")
    dataset = Path(source).name if compatible and isinstance(source, str) and source else None
    score = metadata.get("test_macro_f1")
    if not compatible or type(score) not in (float, int) or not math.isfinite(score) or not 0 <= score <= 1:
        score = None
    info = ModelInfo(type(model).__name__, trees, classes, F.FEATURES, seed, dataset, score, compatible)
    return LoadedModel(lambda row: explain(model, row), f"random_forest {dataset or ''}".strip()[:100], info)


def load_model() -> Optional[LoadedModel]:
    """Modèle entraîné, ou None s'il est absent ou illisible (diagnostic indéterminé)."""
    path = Path(get_settings().diagnosis_model_path)
    try:
        card = path.with_suffix(".json")
        return _load(str(path), path.stat().st_mtime_ns, card.stat().st_mtime_ns if card.exists() else None)
    except FileNotFoundError:
        logger.warning("Modèle de diagnostic absent (%s).", path)
    except Exception:  # noqa: BLE001 - un modèle illisible ne doit pas arrêter la collecte
        logger.exception("Modèle de diagnostic illisible (%s).", path)
    return None


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# --- quand diagnostiquer --------------------------------------------------------------


def _reference_time(db: Session, incident: Incident) -> datetime:
    """Début de l'épisode : détection, ou dernière réouverture."""
    reopened = db.execute(
        select(func.max(IncidentEvent.created_at)).where(
            IncidentEvent.incident_id == incident.id, IncidentEvent.to_status == lifecycle.REOPENED
        )
    ).scalar_one()
    return max(_utc(incident.detected_at), _utc(reopened)) if reopened else _utc(incident.detected_at)


def latest_diagnosis(db: Session, incident_id: int) -> Optional[Diagnosis]:
    return db.execute(
        select(Diagnosis).where(Diagnosis.incident_id == incident_id).order_by(Diagnosis.id.desc()).limit(1)
    ).scalar_one_or_none()


def _last_remediation_end(db: Session, application_id: int) -> Optional[datetime]:
    """Fin de la dernière action réellement exécutée sur l'application."""
    value = db.execute(
        select(func.max(RemediationExecution.finished_at))
        .join(RemediationExecution.incident)
        .where(Incident.application_id == application_id, RemediationExecution.executed_at.is_not(None))
    ).scalar_one()
    return _utc(value) if value else None


def diagnosis_window(db: Session, incident: Incident) -> tuple[datetime, datetime]:
    """(premier instant où diagnostiquer, instant limite)."""
    settings = get_settings()
    start = _reference_time(db, incident) + timedelta(seconds=settings.diagnosis_delay_seconds)
    last_end = _last_remediation_end(db, incident.application_id)
    if last_end is not None:
        start = max(start, last_end + F.WINDOW)
    return start, start + timedelta(seconds=settings.diagnosis_deadline_seconds)


def _pending_deadline(db: Session, incident: Incident, now: datetime) -> Optional[datetime]:
    """Échéance si l'épisode courant attend un diagnostic et peut être traité maintenant."""
    if incident.status not in DIAGNOSABLE_STATUSES:
        return None
    settings = get_settings()
    # Un incident ancien jamais diagnostiqué (RecoverAI éteint) n'a plus de mesures utiles : on n'y touche pas.
    horizon = timedelta(
        seconds=settings.diagnosis_delay_seconds + 2 * settings.diagnosis_deadline_seconds + F.WINDOW.total_seconds()
    )
    reference = _reference_time(db, incident)
    if now - reference > horizon:
        return None
    previous = latest_diagnosis(db, incident.id)
    if previous is not None and _utc(previous.created_at) >= reference:
        return None
    start, deadline = diagnosis_window(db, incident)
    return deadline if now >= start else None


def pending_incidents(db: Session, now: datetime) -> list[tuple[Incident, bool]]:
    """Incidents à diagnostiquer maintenant, avec un booléen « dernier essai »."""
    candidates = db.execute(
        select(Incident).where(Incident.status.in_(DIAGNOSABLE_STATUSES))
    ).scalars()
    result = []
    for incident in candidates:
        deadline = _pending_deadline(db, incident, now)
        if deadline is not None:
            result.append((incident, now >= deadline))
    return result


# --- diagnostic -----------------------------------------------------------------------


def _application_containers(db: Session, application_id: int) -> list[Container]:
    return list(
        db.execute(
            select(Container).where(Container.application_id == application_id, Container.state != "removed")
        ).scalars()
    )


def incident_features(db: Session, incident: Incident, now: datetime) -> Optional[dict]:
    """Caractéristiques des 2 dernières minutes de l'application (API + base)."""
    containers = _application_containers(db, incident.application_id)
    api = catalog.find_role(containers, catalog.API)
    if api is None:
        return None
    database = catalog.find_role(containers, catalog.DATABASE)
    since = now - F.WINDOW - F.BASELINE - timedelta(minutes=1)

    def samples(container: Optional[Container]) -> list[F.Sample]:
        if container is None:
            return []
        rows = db.execute(
            select(MetricSample).where(MetricSample.container_id == container.id, MetricSample.collected_at >= since)
        ).scalars()
        return [dataset._sample(row) for row in rows]

    api_samples = samples(api)
    if not api_samples or now - max(s.t for s in api_samples) > F.WINDOW:
        return None  # collecte interrompue : rien de récent à examiner
    checks = db.execute(
        select(HealthCheckResult).where(
            HealthCheckResult.container_id == api.id, HealthCheckResult.checked_at >= since
        )
    ).scalars()
    return F.latest_features(api_samples, samples(database), [dataset._check(c) for c in checks])


def _log_excerpts(containers: list[Container], gateway: Optional[DockerGateway], since: datetime) -> list[str]:
    if gateway is None:
        return []
    lines: list[str] = []
    for container in containers:
        try:
            logs = gateway.container_logs(container.docker_id, since)
        except Exception:  # noqa: BLE001 - les extraits sont un complément, jamais bloquants
            continue
        matching = [line for line in logs.splitlines() if any(p.search(line) for p in LOG_PATTERNS.values())]
        lines += [f"{container.name}: {safe_message(line)[:200]}" for line in matching[-MAX_LOG_LINES:]]
    return lines


def _evidence(db: Session, incident: Incident, features: Optional[dict], gateway: Optional[DockerGateway]) -> dict:
    monitored = [c for c in _application_containers(db, incident.application_id) if c.is_monitored]
    return {
        "rules": [{"code": a.code, "message": a.message} for a in incident.alerts if a.detector == "rule"],
        "anomalies": [
            {"metric": a.code, "value": a.observed_value, "zscore": a.zscore, "message": a.message}
            for a in incident.alerts
            if a.detector == "zscore"
        ],
        "logs": _log_excerpts(monitored, gateway, _utc(incident.detected_at) - F.WINDOW),
        "features": features,
    }


def diagnose(
    db: Session,
    incident: Incident,
    model: Optional[LoadedModel],
    now: datetime,
    last_try: bool,
    gateway: Optional[DockerGateway] = None,
) -> Optional[Diagnosis]:
    """Un arrêt Docker confirmé permet une décision même si la cause reste incertaine."""
    features = incident_features(db, incident, now)
    result = model.predict(features) if model and features else None
    certain = result is not None and not result["uncertain"] and result["cause"] != NORMAL
    if not certain and not last_try and not stops.observed(incident):
        return None

    if not certain and stops.observed(incident):
        message = "Arrêt confirmé par Docker. La cause reste à déterminer."
    elif model is None:
        message = "Diagnostic indéterminé : aucun modèle entraîné n'est installé."
    elif features is None:
        message = "Diagnostic indéterminé : pas assez de mesures récentes."
    elif result["cause"] == NORMAL and not result["uncertain"]:
        message = "Aucune panne connue reconnue : probable fausse alerte, à confirmer."
    elif result["uncertain"]:
        message = UNCERTAIN
    else:
        message = f"Cause probable : {result['cause']} (score indicatif {result['score']:.2f})"

    evidence = _evidence(db, incident, features, gateway)
    # Deux collectes peuvent avoir sélectionné le même épisode. Ne verrouiller
    # l'incident qu'après l'inférence et les lectures Docker, puis vérifier à
    # nouveau dans la transaction qui écrit le diagnostic et son événement.
    db.refresh(incident, with_for_update=True)
    deadline = _pending_deadline(db, incident, now)
    if deadline is None or (not certain and now < deadline and not stops.observed(incident)):
        db.rollback()
        return None

    diagnosis = Diagnosis(
        incident_id=incident.id,
        created_at=now,
        cause=result["cause"] if result else None,
        score=result["score"] if result else None,
        uncertain=not certain,
        message=message,
        alternatives=result["alternatives"] if result else [],
        evidence=evidence,
        top_features=result["top_features"] if result else [],
        model_version=model.version if model else None,
    )
    db.add(diagnosis)
    incident.events.append(IncidentEvent(kind="diagnosis", created_at=now, comment=message))
    db.commit()
    logger.info("Incident %s : %s", incident.id, message)
    return diagnosis


def diagnose_pending(
    db: Session,
    propose: Callable[[Session, Incident, Diagnosis], object],
    gateway: Optional[DockerGateway] = None,
    model_loader: Callable[[], Optional[LoadedModel]] = load_model,
    now: Optional[datetime] = None,
) -> int:
    """Propose une action pour les causes sûres et les arrêts confirmés en production."""
    now = now or datetime.now(timezone.utc)
    pending = pending_incidents(db, now)
    if not pending:
        return 0
    model = model_loader()
    done = 0
    for incident, last_try in pending:
        diagnosis = diagnose(db, incident, model, now, last_try, gateway)
        if diagnosis is None:
            continue
        done += 1
        if incident.status == lifecycle.INVESTIGATING:
            continue  # quelqu'un s'en occupe déjà : le diagnostic l'aide, sans agir à sa place
        if not diagnosis.uncertain or stops.observed(incident):
            propose(db, incident, diagnosis)
        if incident.status in (lifecycle.DETECTED, lifecycle.REOPENED) and not _has_active(db, incident):
            change_status(db, incident, lifecycle.INVESTIGATING, None, diagnosis.message, manual=False)
    return done


def _has_active(db: Session, incident: Incident) -> bool:
    from app.modules.remediation.statuses import ACTIVE

    return (
        db.execute(
            select(RemediationExecution.id)
            .where(
                RemediationExecution.incident_id == incident.id,
                RemediationExecution.status.in_(ACTIVE),
                RemediationExecution.finished_at.is_(None),
            )
            .limit(1)
        ).first()
        is not None
    )

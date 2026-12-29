"""Résultats mesurés (cahier §7, §5.13) : lecture seule des fichiers produits par les scripts d'évaluation.

Aucun chiffre n'est calculé ni inventé ici : sans fichier, la réponse est vide.
- data/results/<jeu de données>/results.json : app.modules.ml.evaluate
- data/results/<jeu de données>/diagnostic.json : diagnostic seul sur CSV
- data/results/mttr*.json : app.modules.remediation.evaluate
- data/results/b0*.json : app.modules.chaos.baseline_b0 (campagne terminée uniquement)
"""
import json
import logging
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.permissions import require_operator_or_admin
from app.database.models import User
from app.modules.chaos.baseline_b0 import DB_CRASH, DB_CRASH_LABEL
from app.modules.chaos.catalog import SCENARIOS_BY_CODE
from app.modules.ml.detection_eval import DetectionMetrics, h1_met
from app.modules.ml.evaluate import H2_TARGET

logger = logging.getLogger("recoverai.results")

router = APIRouter(prefix="/ml", tags=["Résultats"])


class ResultsResponse(BaseModel):
    # Dernière évaluation de la détection et du diagnostic.
    evaluation: Optional[dict[str, Any]] = None
    # Dernière campagne de remédiation (MTTR).
    recovery: Optional[dict[str, Any]] = None
    # Mêmes pannes avec « restart: always » seul (B0, hypothèse H3).
    baseline_b0: Optional[dict[str, Any]] = None


def _latest(paths: list[Path], accept: Callable[[dict], bool]) -> Optional[dict[str, Any]]:
    """Dernier rapport lisible qui satisfait les critères de sélection."""
    for path in sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Fichier de résultats illisible : %s", path)
            continue
        if isinstance(data, dict) and accept(data):
            return data
    return None


def _evaluation(paths: list[Path]) -> Optional[dict]:
    report = _latest(paths, lambda data: isinstance(data.get("detection"), dict) and bool(data["detection"]))
    if report is None:
        return None
    # Les anciens rapports acceptaient une égalité des faux positifs. Garder les mesures intactes.
    detection = report["detection"]
    scores = []
    for key in ("recoverai", "b1_fixed_thresholds"):
        counts = detection.get(key)
        if not isinstance(counts, dict) or not all(type(counts.get(k)) is int for k in ("tp", "fn", "fp")):
            return report
        scores.append(DetectionMetrics(tp=counts["tp"], fn=counts["fn"], fp=counts["fp"]))
    detection["h1_met"] = h1_met(*scores)
    return report


def _diagnostic(paths: list[Path]) -> Optional[dict]:
    """Adapter les scores du CSV sans publier les identifiants des groupes."""
    def valid(data: dict) -> bool:
        try:
            if not all(type(data[k]) is int and data[k] > 0 for k in ("train", "test")):
                return False
            for key in ("random_forest", "rules"):
                score = data[key]
                labels, matrix = score["labels"], score["confusion_matrix"]
                if not isinstance(labels, list) or not labels or labels != data["rules"]["labels"]:
                    return False
                if not isinstance(matrix, list) or len(matrix) != len(labels):
                    return False
                if not all(isinstance(row, list) and len(row) == len(labels)
                           and all(type(n) is int and n >= 0 for n in row) for row in matrix):
                    return False
                if sum(map(sum, matrix)) != data["test"]:
                    return False
                if not all(0 <= score["per_class"][label]["f1"] <= 1 for label in labels):
                    return False
                if not all(0 <= score[k] <= 1 for k in ("macro_f1", "accuracy")):
                    return False
                faults = score["per_fault"]
                if not 0 <= faults["correct"] <= faults["faults"] <= data["test"]:
                    return False
            return True
        except (KeyError, TypeError, IndexError):
            return False

    report = _latest(paths, valid)
    if report is None:
        return None
    forest, rules = report["random_forest"], report["rules"]
    return {
        "detection": None,
        "evaluated_at": None,
        "diagnosis": {
            "random_forest": forest, "b1_rules": rules,
            "random_forest_per_fault": forest["per_fault"], "b1_rules_per_fault": rules["per_fault"],
            "train_windows": report["train"], "test_windows": report["test"],
            "h2_met": forest["macro_f1"] >= H2_TARGET,
        },
    }


def _plan(report: dict, *, baseline: bool = False) -> Optional[list[tuple]]:
    """Plan ordonné des pannes réellement injectées. Les anciens rapports restent lisibles sans verdict."""
    faults, summary = report.get("faults"), report.get("summary")
    if report.get("complete") is not True or not isinstance(faults, list) or not isinstance(summary, dict):
        return None
    plan = []
    for fault in faults:
        if not isinstance(fault, dict):
            return None
        scenario, label = fault.get("scenario"), fault.get("label")
        if baseline and scenario == DB_CRASH and label == DB_CRASH_LABEL:
            continue  # expérience B0 hors protocole, exclue du total
        spec = SCENARIOS_BY_CODE.get(scenario) if isinstance(scenario, str) else None
        seed, parameters = fault.get("seed"), fault.get("parameters")
        if not spec or spec.label != label or type(seed) is not int or not isinstance(parameters, dict):
            return None
        plan.append((scenario, label, seed, parameters))
    counts = Counter(item[1] for item in plan)
    counts["TOTAL"] = len(plan)
    for label, count in counts.items():
        block = summary.get(label)
        if not isinstance(block, dict) or block.get("faults") != count:
            return None
    return plan or None


def _matching_baseline(recovery: Optional[dict], paths: list[Path]) -> Optional[dict]:
    if recovery is None:
        return _latest(paths, lambda data: data.get("complete") is True)
    window = recovery.get("window_seconds")
    plan = _plan(recovery)
    if not plan or not isinstance(window, (int, float)) or window <= 0:
        return None
    return _latest(paths, lambda data: data.get("window_seconds") == window and _plan(data, baseline=True) == plan)


@router.get("/results", response_model=ResultsResponse, summary="Derniers résultats mesurés")
def get_results(_: Annotated[User, Depends(require_operator_or_admin)]) -> ResultsResponse:
    root = Path(get_settings().results_dir)
    recovery = _latest(list(root.glob("mttr*.json")), lambda data: bool(data.get("summary")))
    return ResultsResponse(
        evaluation=_evaluation(list(root.glob("*/results.json"))) or _diagnostic(list(root.glob("*/diagnostic.json"))),
        recovery=recovery,
        baseline_b0=_matching_baseline(recovery, list(root.glob("b0*.json"))),
    )

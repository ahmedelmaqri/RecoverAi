"""Résultats mesurés (cahier §7, §5.13) : lecture seule des fichiers produits par les scripts d'évaluation.

Aucun chiffre n'est calculé ni inventé ici : sans fichier, la réponse est vide.
- data/results/<jeu de données>/results.json : app.modules.ml.evaluate
- data/results/mttr*.json : app.modules.remediation.evaluate
- data/results/b0*.json : app.modules.chaos.baseline_b0 (campagne terminée uniquement)
"""
import json
import logging
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.permissions import require_operator_or_admin
from app.database.models import User

logger = logging.getLogger("recoverai.results")

router = APIRouter(prefix="/ml", tags=["Résultats"])


class ResultsResponse(BaseModel):
    # Dernière évaluation de la détection et du diagnostic.
    evaluation: Optional[dict[str, Any]] = None
    # Dernière campagne de remédiation (MTTR).
    recovery: Optional[dict[str, Any]] = None
    # Mêmes pannes avec « restart: always » seul (B0, hypothèse H3).
    baseline_b0: Optional[dict[str, Any]] = None


def _latest(paths: list[Path], required: str) -> Optional[dict[str, Any]]:
    """Fichier le plus récent qui contient la clé attendue ; un fichier illisible est ignoré."""
    for path in sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Fichier de résultats illisible : %s", path)
            continue
        if isinstance(data, dict) and data.get(required):
            return data
    return None


@router.get("/results", response_model=ResultsResponse, summary="Derniers résultats mesurés")
def get_results(_: Annotated[User, Depends(require_operator_or_admin)]) -> ResultsResponse:
    root = Path(get_settings().results_dir)
    return ResultsResponse(
        evaluation=_latest(list(root.glob("*/results.json")), "detection"),
        recovery=_latest(list(root.glob("mttr*.json")), "summary"),
        baseline_b0=_latest(list(root.glob("b0*.json")), "complete"),
    )

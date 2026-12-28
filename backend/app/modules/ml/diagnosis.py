"""Diagnostic de la cause (cahier §5.7) : baseline à règles écrites à la main et Random Forest.

Les deux travaillent sur les mêmes fenêtres de 2 min (app.modules.ml.features).
Le Random Forest gère les valeurs manquantes (scikit-learn ≥ 1.4) : un CPU NULL
parce que le conteneur est arrêté est une information, pas un zéro.
"""
import math
from typing import Optional

import numpy as np
from sklearn.ensemble import RandomForestClassifier

from app.modules.chaos import catalog
from app.modules.ml.features import FEATURES

UNCERTAIN_THRESHOLD = 0.5


def to_float(value) -> float:
    if value is None or value == "":
        return math.nan
    return float(value)


def matrix(rows: list[dict]) -> np.ndarray:
    return np.array([[to_float(row.get(name)) for name in FEATURES] for row in rows], dtype=float)


def _get(row: dict, name: str) -> Optional[float]:
    value = to_float(row.get(name))
    return None if math.isnan(value) else value


def rule_based(row: dict) -> str:
    """Baseline B1 (cahier §7.2) : règles d'expert simples, sans apprentissage."""
    running = _get(row, "api_running_ratio")
    if (running is not None and running < 1) or (_get(row, "api_exit_nonzero") or 0) > 0:
        return catalog.MEMORY_EXHAUSTION if (_get(row, "api_oom_killed") or 0) > 0 else catalog.CONTAINER_CRASH
    db_running = _get(row, "db_running_ratio")
    if (
        (db_running is not None and db_running < 1)
        or (_get(row, "hc_dependency_down_ratio") or 0) > 0
        or (_get(row, "api_log_connection_refused") or 0) > 0
    ):
        return catalog.DEPENDENCY_DB_DOWN
    if (_get(row, "api_mem_pct_max") or 0) > 80:
        return catalog.MEMORY_EXHAUSTION
    if (_get(row, "api_cpu_max") or 0) > 40:
        return catalog.CPU_SATURATION
    if (_get(row, "api_log_error") or 0) > 10:
        return catalog.APP_ERROR_5XX
    return catalog.NORMAL


def train_random_forest(rows: list[dict], seed: int) -> RandomForestClassifier:
    model = RandomForestClassifier(
        n_estimators=300,
        class_weight="balanced",
        min_samples_leaf=2,
        random_state=seed,
        n_jobs=1,
    )
    model.fit(matrix(rows), [row["label"] for row in rows])
    return model


def explain(model: RandomForestClassifier, row: dict) -> dict:
    """Cause probable, score indicatif (non calibré), deux alternatives, caractéristiques importantes."""
    scores = model.predict_proba(matrix([row]))[0]
    ranked = sorted(zip(model.classes_, scores), key=lambda item: item[1], reverse=True)
    cause, score = ranked[0]
    top = sorted(zip(FEATURES, model.feature_importances_), key=lambda item: item[1], reverse=True)[:5]
    return {
        "cause": cause,
        "score": round(float(score), 3),
        "uncertain": float(score) < UNCERTAIN_THRESHOLD,
        "alternatives": [{"cause": c, "score": round(float(s), 3)} for c, s in ranked[1:3]],
        "top_features": [{"feature": f, "importance": round(float(i), 4), "value": row.get(f)} for f, i in top],
    }

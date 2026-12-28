"""Script d'évaluation unique (cahier §7.6) :

    docker compose exec backend python -m app.modules.ml.evaluate --dataset data/dataset.csv

Recalcule toutes les métriques à partir du jeu de données exporté :
1. découpage par panne, 70 / 30 stratifié, figé dans `<dataset>.split.json` ;
2. détection (H1) : seuils fixes B1 face à RecoverAI (règles + z-score, k et m réglés
   sur la validation), par événement : précision, rappel, F1, fausses alertes / h, MTTD ;
3. diagnostic (H2) : règles B1 face au Random Forest, entraîné sur l'entraînement
   (+ validation) et mesuré sur le test figé : P / R / F1 par classe, macro-F1,
   matrices de confusion ;
4. écrit `results.json`, `results.md`, les graphiques (matplotlib) et le modèle.

Les objectifs (H1, H2) sont rapportés tels quels, atteints ou non.
"""
import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import joblib
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

from app.core.config import get_settings
from app.modules.chaos import catalog
from app.modules.ml import detection_eval as D
from app.modules.ml import diagnosis
from app.modules.ml import split as S
from app.modules.ml.dataset import sibling
from app.modules.ml.features import FEATURES

H2_TARGET = 0.75


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def diagnosis_report(y_true: list[str], y_pred: list[str]) -> dict:
    labels = list(catalog.ALL_LABELS)
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0
    )
    present = [label for label in labels if label in set(y_true)]
    return {
        "per_class": {
            label: {
                "precision": round(float(p), 4),
                "recall": round(float(r), 4),
                "f1": round(float(f), 4),
                "support": int(s),
            }
            for label, p, r, f, s in zip(labels, precision, recall, f1, support)
        },
        "macro_f1": round(float(f1_score(y_true, y_pred, labels=present, average="macro", zero_division=0)), 4),
        "accuracy": round(sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true), 4) if y_true else None,
        "labels": labels,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def per_fault_accuracy(rows: list[dict], predictions: list[str]) -> dict:
    """Vote majoritaire des fenêtres d'une même panne : la cause retenue pour l'incident."""
    votes: dict[str, Counter] = {}
    truth: dict[str, str] = {}
    for row, prediction in zip(rows, predictions):
        if row["label"] == catalog.NORMAL:
            continue
        votes.setdefault(row["group"], Counter())[prediction] += 1
        truth[row["group"]] = row["label"]
    correct = sum(votes[g].most_common(1)[0][0] == truth[g] for g in votes)
    return {"faults": len(votes), "correct": correct, "accuracy": round(correct / len(votes), 4) if votes else None}


# --- graphiques -------------------------------------------------------------------


def plot_confusion(report: dict, title: str, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = report["labels"]
    cm = report["confusion_matrix"]
    fig, ax = plt.subplots(figsize=(7.5, 6.5))
    ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(labels)), labels, rotation=40, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.set_xlabel("Classe prédite")
    ax.set_ylabel("Classe réelle")
    ax.set_title(title)
    top = max(max(r) for r in cm) or 1
    for i, row in enumerate(cm):
        for j, value in enumerate(row):
            ax.text(j, i, value, ha="center", va="center", fontsize=8, color="white" if value > top / 2 else "black")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_detection(b1: dict, recoverai: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = ["Précision", "Rappel", "F1"]
    keys = ["precision", "recall", "f1"]
    x = range(len(names))
    fig, ax = plt.subplots(figsize=(6.5, 4))
    ax.bar([i - 0.2 for i in x], [b1[k] or 0 for k in keys], width=0.4, label="B1 seuils fixes", color="#9aa5b1")
    ax.bar([i + 0.2 for i in x], [recoverai[k] or 0 for k in keys], width=0.4, label="RecoverAI", color="#2f6fde")
    ax.set_xticks(list(x), names)
    ax.set_ylim(0, 1.05)
    ax.set_title("Détection par événement (jeu de test)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_importance(model, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ranked = sorted(zip(FEATURES, model.feature_importances_), key=lambda item: item[1])[-12:]
    fig, ax = plt.subplots(figsize=(6.5, 5))
    ax.barh([f for f, _ in ranked], [i for _, i in ranked], color="#2f6fde")
    ax.set_title("Caractéristiques les plus importantes (Random Forest)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# --- rapport ----------------------------------------------------------------------


def _fmt(value) -> str:
    if value is None:
        return "—"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def markdown(results: dict) -> str:
    d, g = results["detection"], results["diagnosis"]
    lines = [
        f"# Résultats RecoverAI — {results['dataset']}",
        "",
        f"Évalué le {results['evaluated_at']} (commit `{results['git_commit']}`), découpage figé : graine {results['split']['seed']}.",
        "",
        "## Détection (H1, par événement, jeu de test)",
        "",
        "| Détecteur | VP | FN | FP | Précision | Rappel | F1 | Fausses alertes / h | MTTD (s) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, key in (("B1 seuils fixes", "b1_fixed_thresholds"), ("RecoverAI (règles + z-score)", "recoverai")):
        m = d[key]
        lines.append(
            f"| {name} | {m['tp']} | {m['fn']} | {m['fp']} | {_fmt(m['precision'])} | {_fmt(m['recall'])} | "
            f"{_fmt(m['f1'])} | {_fmt(m['false_alerts_per_hour'])} | {_fmt(m['mttd_seconds'])} |"
        )
    lines += [
        "",
        f"k = {d['tuned']['k']}, m = {d['tuned']['m']} (réglés sur la validation). "
        f"Heures normales de test : {d['recoverai']['normal_hours']}. "
        f"**H1 {'atteinte' if d['h1_met'] else 'non atteinte'}.**",
        "",
        "## Diagnostic (H2, fenêtres du jeu de test)",
        "",
        "| Classe | F1 règles B1 | F1 Random Forest | Support |",
        "|---|---|---|---|",
    ]
    for label in catalog.ALL_LABELS:
        rf, rules = g["random_forest"]["per_class"][label], g["b1_rules"]["per_class"][label]
        lines.append(f"| {label} | {_fmt(rules['f1'])} | {_fmt(rf['f1'])} | {rf['support']} |")
    lines += [
        f"| **macro-F1** | **{_fmt(g['b1_rules']['macro_f1'])}** | **{_fmt(g['random_forest']['macro_f1'])}** | |",
        "",
        f"Par panne (vote majoritaire) : {g['random_forest_per_fault']['correct']} / "
        f"{g['random_forest_per_fault']['faults']} causes correctes. "
        f"**H2 (macro-F1 ≥ {H2_TARGET}) {'atteinte' if g['h2_met'] else 'non atteinte'}.**",
        "",
        "Graphiques : `confusion_random_forest.png`, `confusion_rules.png`, `detection.png`, `feature_importance.png`.",
    ]
    return "\n".join(lines) + "\n"


def run(dataset: Path, out_dir: Path, seed: int) -> dict:
    settings = get_settings()
    rows = load_rows(dataset)
    if not rows:
        raise SystemExit("Jeu de données vide.")
    group_labels = {row["group"]: row["label"] for row in rows}
    assignment, created = S.load_or_create(sibling(dataset, ".split.json"), group_labels, seed)
    frozen_seed = json.loads(sibling(dataset, ".split.json").read_text(encoding="utf-8"))["seed"]

    def part(names: set[str]) -> list[dict]:
        return [row for row in rows if assignment.get(row["group"]) in names]

    train_rows, test_rows = part({S.TRAIN, S.VALIDATION}), part({S.TEST})
    if not test_rows or not train_rows:
        raise SystemExit("Pas assez de pannes pour séparer entraînement et test.")

    # Diagnostic
    model = diagnosis.train_random_forest(train_rows, seed)
    y_true = [row["label"] for row in test_rows]
    rf_pred = list(model.predict(diagnosis.matrix(test_rows)))
    rules_pred = [diagnosis.rule_based(row) for row in test_rows]
    rf_report = diagnosis_report(y_true, rf_pred)
    rules_report = diagnosis_report(y_true, rules_pred)

    # Détection
    meta_file = sibling(dataset, ".meta.json")
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    timeline = D.load_timeline(
        sibling(dataset, ".samples.csv"),
        sibling(dataset, ".checks.csv"),
        sibling(dataset, ".faults.csv"),
        meta.get("collection_interval_seconds", settings.collection_interval_seconds),
    )
    timeline.collection_history = meta.get("collection_history", [])
    rules = D.rule_alerts(timeline)
    replay = D.ZScoreReplay(timeline, settings.baseline_min_samples, settings.baseline_ready_samples)
    k, m, grid = D.tune(replay, rules, timeline, assignment)
    b1 = D.evaluate(D.fixed_threshold_alerts(timeline), timeline, assignment, {S.TEST})
    ours = D.evaluate(rules + replay.alerts(k, m), timeline, assignment, {S.TEST})

    counts = Counter((assignment.get(row["group"]), row["label"]) for row in rows)
    results = {
        "dataset": dataset.name,
        "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": os.environ.get("GIT_COMMIT", "unknown"),
        "split": {
            "seed": frozen_seed,
            "created_now": created,
            "windows": {f"{s}/{l}": n for (s, l), n in sorted(counts.items(), key=lambda x: (str(x[0][0]), x[0][1]))},
            "groups": dict(Counter(assignment.values())),
        },
        "detection": {
            "b1_fixed_thresholds": b1.as_dict(),
            "recoverai": ours.as_dict(),
            "tuned": {"k": k, "m": m},
            "validation_grid": grid,
            "h1_met": D.h1_met(ours, b1),
        },
        "diagnosis": {
            "random_forest": rf_report,
            "b1_rules": rules_report,
            "random_forest_per_fault": per_fault_accuracy(test_rows, rf_pred),
            "b1_rules_per_fault": per_fault_accuracy(test_rows, rules_pred),
            "h2_met": rf_report["macro_f1"] >= H2_TARGET,
            "train_windows": len(train_rows),
            "test_windows": len(test_rows),
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "results.md").write_text(markdown(results), encoding="utf-8")
    plot_confusion(rf_report, "Random Forest — jeu de test", out_dir / "confusion_random_forest.png")
    plot_confusion(rules_report, "Règles B1 — jeu de test", out_dir / "confusion_rules.png")
    detection = results["detection"]
    plot_detection(detection["b1_fixed_thresholds"], detection["recoverai"], out_dir / "detection.png")
    plot_importance(model, out_dir / "feature_importance.png")
    joblib.dump(model, out_dir / "random_forest.joblib")
    (out_dir / "random_forest.json").write_text(
        json.dumps(
            {
                "type": "RandomForestClassifier",
                "params": model.get_params(),
                "features": FEATURES,
                "classes": list(model.classes_),
                "dataset": dataset.name,
                "trained_on": "train + validation",
                "test_macro_f1": rf_report["macro_f1"],
            },
            indent=2,
            ensure_ascii=False,
            default=str,
        ),
        encoding="utf-8",
    )
    return results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Évaluation RecoverAI (détection H1, diagnostic H2)")
    parser.add_argument("--dataset", required=True, help="CSV exporté par app.modules.ml.dataset")
    parser.add_argument("--out", help="Dossier des résultats (par défaut : data/results/<nom du jeu>)")
    parser.add_argument("--seed", type=int, default=42, help="Graine du découpage (utilisée seulement à sa création)")
    args = parser.parse_args(argv)
    dataset = Path(args.dataset)
    out = Path(args.out) if args.out else dataset.parent / "results" / dataset.name.removesuffix(".csv")
    results = run(dataset, out, args.seed)
    print(markdown(results))
    print(f"Résultats écrits dans {out}")


if __name__ == "__main__":
    main()

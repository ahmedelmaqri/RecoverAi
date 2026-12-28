"""Découpage sans fuite de données (cahier §7.4).

On découpe par **groupe**, jamais par fenêtre : une panne (`run-<id>`) ou un bloc
de 10 min de fonctionnement normal (`normal-<bloc>`) est entièrement en
entraînement, en validation ou en test. Répartition 70 / 30 stratifiée par
classe ; une partie de l'entraînement (la validation) sert à régler k et m du
z-score. Le découpage est enregistré une fois (`*.split.json`) puis **figé** :
les évaluations suivantes le relisent au lieu de le refaire.
"""
import json
import random
from collections import defaultdict
from pathlib import Path

TRAIN = "train"
VALIDATION = "validation"
TEST = "test"


def _take(count: int, ratio: float) -> int:
    """Au moins un groupe dès qu'il y en a deux, sans jamais tout prendre."""
    if count < 2:
        return 0
    return min(count - 1, max(1, round(count * ratio)))


def split_groups(
    group_labels: dict[str, str], seed: int, test_ratio: float = 0.3, validation_ratio: float = 0.25
) -> dict[str, str]:
    """group → train / validation / test, stratifié par classe et reproductible."""
    by_label: dict[str, list[str]] = defaultdict(list)
    for group, label in group_labels.items():
        by_label[label].append(group)
    rng = random.Random(seed)
    assignment: dict[str, str] = {}
    for label in sorted(by_label):
        groups = sorted(by_label[label])
        rng.shuffle(groups)
        n_test = _take(len(groups), test_ratio)
        rest = groups[n_test:]
        n_val = _take(len(rest), validation_ratio)
        for group in groups[:n_test]:
            assignment[group] = TEST
        for group in rest[:n_val]:
            assignment[group] = VALIDATION
        for group in rest[n_val:]:
            assignment[group] = TRAIN
    return assignment


def load_or_create(path: Path, group_labels: dict[str, str], seed: int) -> tuple[dict[str, str], bool]:
    """Relit le découpage figé s'il existe ; sinon le crée et l'enregistre. Renvoie (découpage, créé)."""
    if path.exists():
        frozen = json.loads(path.read_text(encoding="utf-8"))
        assignment = frozen["groups"]
        missing = sorted(set(group_labels) - set(assignment))
        if missing:
            # Nouvelles données depuis le gel : elles vont en entraînement, jamais en test.
            for group in missing:
                assignment[group] = TRAIN
            frozen["groups"] = assignment
            frozen.setdefault("added_after_freeze", []).extend(missing)
            path.write_text(json.dumps(frozen, indent=2, ensure_ascii=False), encoding="utf-8")
        return assignment, False
    assignment = split_groups(group_labels, seed)
    path.write_text(
        json.dumps({"seed": seed, "test_ratio": 0.3, "groups": assignment}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return assignment, True

"""Cycle de vie d'un incident (cahier §5.6).

Detected → Investigating → Awaiting Approval → Remediating → Verifying Recovery
→ Resolved → Closed, avec Reopened possible. Les étapes de remédiation sont
pilotées par le lot 6 ; à la main, on peut seulement investiguer, résoudre,
fermer et rouvrir.
"""
DETECTED = "DETECTED"
INVESTIGATING = "INVESTIGATING"
AWAITING_APPROVAL = "AWAITING_APPROVAL"
REMEDIATING = "REMEDIATING"
VERIFYING_RECOVERY = "VERIFYING_RECOVERY"
RESOLVED = "RESOLVED"
CLOSED = "CLOSED"
REOPENED = "REOPENED"

ALL_STATUSES = (
    DETECTED,
    INVESTIGATING,
    AWAITING_APPROVAL,
    REMEDIATING,
    VERIFYING_RECOVERY,
    RESOLVED,
    CLOSED,
    REOPENED,
)
# Un incident « ouvert » peut encore recevoir des alertes.
OPEN_STATUSES = tuple(s for s in ALL_STATUSES if s not in (RESOLVED, CLOSED))

TRANSITIONS: dict[str, tuple[str, ...]] = {
    DETECTED: (INVESTIGATING, AWAITING_APPROVAL, RESOLVED),
    INVESTIGATING: (AWAITING_APPROVAL, RESOLVED),
    AWAITING_APPROVAL: (REMEDIATING, INVESTIGATING),
    REMEDIATING: (VERIFYING_RECOVERY,),
    VERIFYING_RECOVERY: (RESOLVED, INVESTIGATING),
    RESOLVED: (CLOSED, REOPENED),
    CLOSED: (REOPENED,),
    REOPENED: (INVESTIGATING, AWAITING_APPROVAL, RESOLVED),
}
# Transitions qu'un utilisateur peut faire à la main (les autres passent par la remédiation).
MANUAL_TARGETS = (INVESTIGATING, RESOLVED, CLOSED, REOPENED)


def can_transition(current: str, target: str, manual: bool = True) -> bool:
    if target not in TRANSITIONS.get(current, ()):
        return False
    return target in MANUAL_TARGETS or not manual

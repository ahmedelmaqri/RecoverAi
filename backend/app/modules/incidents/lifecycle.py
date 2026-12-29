"""Cycle de vie d'un incident (cahier §5.6).

Detected → Investigating → Awaiting Approval → Remediating → Verifying Recovery
→ Resolved → Closed, avec Reopened possible. Les étapes de remédiation sont
pilotées par app.modules.remediation ; à la main, on peut seulement investiguer, résoudre,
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
OBSOLETE = "OBSOLETE"
MAINTENANCE = "MAINTENANCE"

ALL_STATUSES = (
    DETECTED,
    INVESTIGATING,
    AWAITING_APPROVAL,
    REMEDIATING,
    VERIFYING_RECOVERY,
    RESOLVED,
    CLOSED,
    REOPENED,
    OBSOLETE,
    MAINTENANCE,
)
# Un incident « ouvert » peut encore recevoir des alertes.
OPEN_STATUSES = tuple(s for s in ALL_STATUSES if s not in (RESOLVED, CLOSED, OBSOLETE, MAINTENANCE))

TRANSITIONS: dict[str, tuple[str, ...]] = {
    DETECTED: (INVESTIGATING, AWAITING_APPROVAL, REMEDIATING, RESOLVED, OBSOLETE, MAINTENANCE),
    INVESTIGATING: (AWAITING_APPROVAL, REMEDIATING, RESOLVED, OBSOLETE, MAINTENANCE),
    AWAITING_APPROVAL: (REMEDIATING, INVESTIGATING),
    REMEDIATING: (VERIFYING_RECOVERY, INVESTIGATING),
    VERIFYING_RECOVERY: (RESOLVED, INVESTIGATING),
    RESOLVED: (CLOSED, REOPENED),
    CLOSED: (REOPENED,),
    OBSOLETE: (),
    MAINTENANCE: (DETECTED, INVESTIGATING, REOPENED, OBSOLETE),
    REOPENED: (INVESTIGATING, AWAITING_APPROVAL, REMEDIATING, RESOLVED, OBSOLETE, MAINTENANCE),
}
# Transitions qu'un utilisateur peut faire à la main (les autres passent par la remédiation).
MANUAL_TARGETS = (INVESTIGATING, RESOLVED, CLOSED, REOPENED)


# Pendant une remédiation, seul le worker fait avancer l'incident.
LOCKED = (REMEDIATING, VERIFYING_RECOVERY)


def can_transition(current: str, target: str, manual: bool = True) -> bool:
    if manual and current == MAINTENANCE:
        return False
    if target not in TRANSITIONS.get(current, ()) or (manual and current in LOCKED):
        return False
    return target in MANUAL_TARGETS or not manual

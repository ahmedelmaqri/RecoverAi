"""Statuts d'une remédiation (cahier §5.10), plus les fins sans succès."""
ACTION_REQUESTED = "ACTION_REQUESTED"  # attend l'approbation d'un Admin
ACTION_APPROVED = "ACTION_APPROVED"  # approuvée (Admin ou politique), confiée au worker
ACTION_EXECUTED = "ACTION_EXECUTED"  # Docker a accepté l'action
TECHNICAL_SUCCESS = "TECHNICAL_SUCCESS"  # le conteneur est dans l'état attendu
SERVICE_RECOVERED = "SERVICE_RECOVERED"  # le service répond de nouveau normalement
RECOVERY_FAILED = "RECOVERY_FAILED"  # action exécutée, service non rétabli dans le délai
EXECUTION_FAILED = "EXECUTION_FAILED"  # l'action elle-même a échoué
REJECTED = "REJECTED"  # refusée par un Admin
CANCELLED = "CANCELLED"  # précondition devenue fausse, rien n'a été exécuté

# En cours tant que finished_at est vide (un arrêt volontaire se termine en TECHNICAL_SUCCESS).
ACTIVE = (ACTION_REQUESTED, ACTION_APPROVED, ACTION_EXECUTED, TECHNICAL_SUCCESS)

ORIGIN_USER = "user"
ORIGIN_POLICY = "policy"

// Mots de l'interface : un code de l'API a une seule traduction, partout.

export type Tone = "ok" | "warn" | "bad" | "busy" | "idle";

export const INCIDENT_STATUS: Record<string, [string, Tone]> = {
  DETECTED: ["Détecté", "bad"],
  INVESTIGATING: ["À examiner", "bad"],
  AWAITING_APPROVAL: ["Attend une approbation", "warn"],
  REMEDIATING: ["Réparation en cours", "busy"],
  VERIFYING_RECOVERY: ["Vérification en cours", "busy"],
  RESOLVED: ["Résolu", "ok"],
  CLOSED: ["Fermé", "idle"],
  REOPENED: ["Rouvert", "bad"],
};

export const REMEDIATION_STATUS: Record<string, [string, Tone]> = {
  ACTION_REQUESTED: ["Attend une approbation", "warn"],
  ACTION_APPROVED: ["Approuvée, en attente du worker", "busy"],
  ACTION_EXECUTED: ["Action exécutée", "busy"],
  TECHNICAL_SUCCESS: ["Conteneur dans l'état attendu", "busy"],
  SERVICE_RECOVERED: ["Service rétabli", "ok"],
  RECOVERY_FAILED: ["Service non rétabli", "bad"],
  EXECUTION_FAILED: ["Action en échec", "bad"],
  REJECTED: ["Refusée", "idle"],
  CANCELLED: ["Annulée", "idle"],
};

export const CAUSE: Record<string, string> = {
  NORMAL: "Fonctionnement normal",
  CONTAINER_CRASH: "Arrêt brutal du conteneur",
  MEMORY_EXHAUSTION: "Mémoire épuisée",
  CPU_SATURATION: "Processeur saturé",
  DEPENDENCY_DB_DOWN: "Base de données arrêtée",
  APP_ERROR_5XX: "Erreurs 500 de l'application",
};

export const FEATURE: Record<string, string> = {
  cpu: "Processeur", mem: "Mémoire", log: "Logs", hc: "Contrôle de santé", latency: "Latence",
};

export const ENVIRONMENT: Record<string, string> = {
  development: "Développement", testing: "Test", production: "Production",
};

export const RISK: Record<string, string> = { low: "Risque faible", high: "Risque élevé" };

export const APP_STATUS: Record<string, [string, Tone]> = {
  PENDING: ["À valider", "warn"],
  VALIDATED: ["Validée", "ok"],
  REJECTED: ["Rejetée", "idle"],
  INACTIVE: ["Inactive", "idle"],
};

export const BASELINE: Record<string, string> = {
  collecting: "Référence en cours de collecte",
  learning: "Référence en apprentissage",
  ready: "Référence prête",
};

export const CONTAINER_STATE: Record<string, [string, Tone]> = {
  running: ["En marche", "ok"],
  exited: ["Arrêté", "bad"],
  created: ["Jamais démarré", "idle"],
  restarting: ["Redémarre", "warn"],
  paused: ["En pause", "warn"],
  dead: ["Mort", "bad"],
  removed: ["Supprimé", "idle"],
};

export const APPROVAL_STATUS: Record<string, [string, Tone]> = {
  PENDING: ["En attente", "warn"],
  APPROVED: ["Approuvée", "ok"],
  REJECTED: ["Refusée", "idle"],
  CANCELLED: ["Annulée", "idle"],
};

export const RUN_STATUS: Record<string, [string, Tone]> = {
  pending: ["En attente", "busy"],
  running: ["En cours", "busy"],
  completed: ["Terminée", "ok"],
  failed: ["En échec", "bad"],
};

export const AUDIT_ACTION: Record<string, string> = {
  "auth.login": "Connexion",
  "auth.login_failed": "Connexion refusée",
  "application.decided": "Décision sur une application",
  "container.permissions_changed": "Autorisations d'un conteneur modifiées",
  "environment.updated": "Environnement modifié",
  "settings.updated": "Paramètres modifiés",
  "dataset.exported": "Jeu de données exporté",
  "user.created": "Compte créé",
  "user.updated": "Compte modifié",
  "user.deleted": "Compte supprimé",
  "chaos.run_requested": "Panne de test lancée",
  "remediation.requested": "Réparation demandée",
  "remediation.approved": "Réparation approuvée",
  "remediation.approved_by_policy": "Réparation autorisée par la politique",
  "remediation.rejected": "Réparation refusée",
  "remediation.cancelled": "Réparation annulée",
  "incident.recovered_externally": "Service rétabli sans réparation de RecoverAI",
  "incident.performance_recovered": "Performances rétablies après réparation",
  "remediation.executed": "Action exécutée",
  "remediation.failed": "Réparation en échec",
  "remediation.stopped_container": "Conteneur arrêté",
  "remediation.service_recovered": "Service rétabli",
};

const EVENT_KIND: Record<string, string> = {
  created: "Incident ouvert",
  alert_attached: "Alerte rattachée",
  diagnosis: "Diagnostic",
  remediation: "Réparation",
  comment: "Commentaire",
};

export function eventLabel(kind: string, to: string | null): string {
  if (kind === "status_changed" && to) return INCIDENT_STATUS[to]?.[0] ?? to;
  return EVENT_KIND[kind] ?? kind;
}

export const cause = (code: string | null) => (code ? CAUSE[code] ?? code : "Cause inconnue");

// --- nombres et temps ---------------------------------------------------------------

const clock = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const day = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const time = (iso: string | number) => clock.format(new Date(iso));
export const date = (iso: string) => day.format(new Date(iso));

export function duration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 120) return `${s}\u00a0s`;
  if (s < 7200) return `${Math.floor(s / 60)}\u00a0min${s % 60 ? `\u00a0${String(s % 60).padStart(2, "0")}` : ""}`;
  if (s < 172800) return `${Math.round(s / 3600)}\u00a0h`;
  return `${Math.round(s / 86400)} jours`;
}

export const number = (value: number | null | undefined, digits = 1) =>
  value === null || value === undefined ? "—" : value.toLocaleString("fr-FR", { maximumFractionDigits: digits });

// Virgule fixe, pour comparer des scores en colonne.
export const score = (value: number) =>
  value.toLocaleString("fr-FR", { minimumFractionDigits: 3, maximumFractionDigits: 3 });

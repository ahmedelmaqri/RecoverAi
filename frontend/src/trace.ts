// Étapes d'un incident sur l'axe du temps, à partir des seuls horodatages de l'API.
import type { ChaosRun, Diagnosis, IncidentDetail, Remediation } from "./api";

export interface Phase { key: string; label: string; from: number; to: number; running: boolean }

const ms = (iso: string | null | undefined) => (iso ? Date.parse(iso) : null);

export function performanceAlert(incident: IncidentDetail) {
  return incident.alerts.length && incident.alerts.every(a => a.detector === "zscore")
    ? incident.alerts[0] : null;
}

/** Panne de laboratoire à l'origine de l'incident : même application, commencée juste avant l'alerte. */
export function matchingRun(incident: IncidentDetail, runs: ChaosRun[], containerIds: number[]): ChaosRun | null {
  const detected = Date.parse(incident.detected_at);
  return (
    runs.find((run) => {
      const start = ms(run.fault_started_at);
      if (start === null || !containerIds.includes(run.container_id)) return false;
      const end = ms(run.fault_ended_at) ?? Infinity;
      // L'alerte porte l'heure de début de la collecte, qui peut précéder la panne de quelques secondes.
      return start - 10_000 <= detected && detected <= end;
    }) ?? null
  );
}

export function phases(
  incident: IncidentDetail, diagnosis: Diagnosis | null, remediation: Remediation | null, run: ChaosRun | null, now: number,
): Phase[] {
  const detected = Date.parse(incident.detected_at);
  const over = ms(incident.resolved_at) ?? ms(incident.closed_at);
  const result: Phase[] = [];
  const add = (key: string, label: string, from: number | null, to: number | null) => {
    if (from === null) return;
    const end = to ?? over ?? now;
    if (end - from >= 1000) result.push({ key, label, from, to: end, running: to === null && over === null });
  };

  add("detect", "Panne non détectée", ms(run?.fault_started_at), detected);
  const requested = ms(remediation?.requested_at);
  const diagnosed = ms(diagnosis?.created_at);
  if (!remediation && performanceAlert(incident) &&
      !incident.events.some(e => e.to_status && e.user_name)) {
    add("verify", "Suivi des mesures", detected, null);
    return result;
  }
  // Proposée par RecoverAI : la demande suit le diagnostic. Demandée par un utilisateur : quelqu'un a d'abord examiné.
  const examined = remediation?.origin === "user" && diagnosed !== null && requested !== null && diagnosed < requested;
  add("diagnose", "Recherche de la cause", detected, examined ? diagnosed : requested ?? diagnosed);
  if (remediation && requested !== null) {
    const approved = ms(remediation.approved_at);
    const finished = ms(remediation.finished_at);
    if (examined) add("human", "Examen par un humain", diagnosed, requested);
    if (remediation.approval_id !== null) add("approve", "Attente d'approbation", requested, approved ?? finished);
    if (approved !== null) {
      const executed = ms(remediation.executed_at);
      add("repair", "Réparation", approved, executed ?? finished);
      if (executed !== null) add("verify", "Vérification", executed, finished);
    }
    if (finished !== null && remediation.logs.some(log => log.kind === "monitor_metrics")) {
      add("verify", "Suivi des mesures", finished, null);
    } else if (finished !== null && remediation.status !== "SERVICE_RECOVERED") {
      if (remediation.status === "RECOVERY_FAILED" || remediation.logs.some(log => log.kind === "external_start")) add("verify", "Contrôle de stabilité", finished, null);
      else add("human", "Examen par un humain", finished, null);
    }
  } else if (diagnosed !== null) {
    add("human", "Examen par un humain", diagnosed, null);
  }
  return result;
}

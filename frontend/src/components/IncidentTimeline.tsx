import { useState } from "react";
import type { IncidentDetail, IncidentEvent } from "../api";
import { CAUSE, duration, eventLabel, type Tone } from "../labels";
import { Icon, type IconName } from "./Brand";
import { Section } from "./ui";
import "./activity.css";

const steps: Record<string, [string, IconName, Tone]> = {
  DETECTED: ["Incident détecté", "incident", "bad"],
  INVESTIGATING: ["Investigation", "eye", "busy"],
  AWAITING_APPROVAL: ["Approbation demandée", "approval", "warn"],
  REMEDIATING: ["Réparation lancée", "wrench", "busy"],
  VERIFYING_RECOVERY: ["Vérification du rétablissement", "pulse", "busy"],
  RESOLVED: ["Incident résolu", "check", "ok"],
  OBSOLETE: ["Incident obsolète", "lock", "idle"],
  MAINTENANCE: ["Maintenance", "wrench", "warn"],
  CLOSED: ["Incident fermé", "lock", "idle"],
  REOPENED: ["Incident rouvert", "refresh", "bad"],
  diagnosis: ["Diagnostic", "pulse", "busy"],
  comment: ["Commentaire", "message", "idle"],
  remediation: ["Décision de réparation", "wrench", "busy"],
  alert_attached: ["Alerte rattachée", "incident", "warn"],
};
const when = new Intl.DateTimeFormat("fr-FR", {
  day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit",
});

function describe(event: IncidentEvent): [string, IconName, Tone] {
  if (event.to_status === "INVESTIGATING" && ["REMEDIATING", "VERIFYING_RECOVERY"].includes(event.from_status ?? "")) {
    return ["Retour en investigation", "wrench", "warn"];
  }
  return steps[event.to_status ?? event.kind] ?? [eventLabel(event.kind, event.to_status), "pulse", "idle"];
}

export function IncidentTimeline({ incident }: { incident: IncidentDetail }) {
  const [showAlerts, setShowAlerts] = useState(false);
  const events = incident.events.filter(e => showAlerts || e.kind !== "alert_attached")
    .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id);
  const start = Date.parse(incident.detected_at);
  return <Section title="Chronologie de l’incident" aside={
    <div className="switch" role="group" aria-label="Événements affichés">
      <button aria-pressed={!showAlerts} onClick={() => setShowAlerts(false)}>Étapes</button>
      <button aria-pressed={showAlerts} onClick={() => setShowAlerts(true)}>Avec les alertes</button>
    </div>
  }>
    <ol className="incident-timeline" aria-label="Chronologie de l’incident">
      {events.map(e => {
        const [label, icon, tone] = describe(e);
        const at = Date.parse(e.created_at);
        const comment = e.kind === "comment" ? e.comment :
          e.comment?.replace(/\b[A-Z][A-Z0-9]*(_[A-Z0-9]+)+\b/g, code => CAUSE[code]?.toLowerCase() ?? code);
        return <li key={e.id}>
          <time dateTime={e.created_at}>{when.format(at)}
            {at > start && <small title="Depuis la détection">+ {duration((at - start) / 1000)}</small>}
          </time>
          <span className={`activity-icon ${tone}`}><Icon name={icon} size={17} /></span>
          <div>
            <div className="row"><strong>{label}</strong><small>{e.user_name ?? "RecoverAI"}</small></div>
            {comment && <p>{comment}</p>}
          </div>
        </li>;
      })}
    </ol>
    {!events.length && <p className="muted">Aucun événement enregistré.</p>}
  </Section>;
}

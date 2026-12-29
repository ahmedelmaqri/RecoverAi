import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { AuditEntry, Page } from "../api";
import { Empty, Loading, PageHead, Pager, Problem } from "../components/ui";
import { useApi } from "../hooks";
import { AUDIT_ACTION, date, ENVIRONMENT } from "../labels";

const LIMIT = 30;
const DETAIL: Record<string, string> = {
  maintenance: "maintenance", rows: "fenêtres", filename: "fichier",
  environment: "environnement", description: "description", auto_remediate_low_risk: "automatisation à faible risque",
  collection_interval_seconds: "intervalle de collecte (s)", cpu_threshold: "seuil CPU (%)", memory_threshold: "seuil RAM (%)",
  remediation_verify_seconds: "délai de vérification (s)", notifications_enabled: "notifications",
  name: "conteneur", container: "conteneur", action: "action", reason: "motif", comment: "commentaire", email: "compte",
  scenario: "scénario", decision: "décision", seconds_since_detection: "secondes depuis la détection", role: "rôle",
};

function details(entry: AuditEntry): string {
  function format(key: string, value: unknown) {
    if (typeof value === "boolean") return value ? "oui" : "non";
    if (key === "environment") return ENVIRONMENT[String(value)] ?? String(value);
    return String(value);
  }
  return Object.entries(entry.details)
    .filter(([key, value]) => DETAIL[key] && value !== null && value !== "")
    .map(([key, value]) => `${DETAIL[key]} : ${format(key, value)}`).join(", ");
}

export function Audit() {
  const [search, setSearch] = useSearchParams();
  const action = search.get("action") ?? "";
  const [offset, setOffset] = useState(0);
  const { data, error } = useApi<Page<AuditEntry>>(`/audit-logs?limit=${LIMIT}&offset=${offset}${action ? `&action=${encodeURIComponent(action)}` : ""}`, 10000);
  return (
    <>
      <PageHead title="Journal d'audit">
        <select aria-label="Filtrer par action" value={action} onChange={(e) => { setSearch(e.target.value ? { action: e.target.value } : {}); setOffset(0); }}>
          <option value="">Toutes les actions</option>
          {Object.entries(AUDIT_ACTION).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
        </select>
      </PageHead>
      <p className="lead">Chaque décision et chaque action, dans l'ordre. Ce journal ne peut être ni modifié ni effacé.</p>
      <Problem error={error} />
      {!data ? !error && <Loading /> : data.items.length === 0 ? <Empty>Aucune entrée pour ce filtre.</Empty> : (
        <div className="scroll">
          <table className="responsive">
            <thead><tr><th>Date</th><th>Action</th><th>Auteur</th><th>Détail</th></tr></thead>
            <tbody>
              {data.items.map((e) => (
                <tr key={e.id}>
                  <td className="nowrap">{date(e.created_at)}</td>
                  <td data-label="Action">{AUDIT_ACTION[e.action] ?? e.action}</td>
                  <td data-label="Auteur">{e.user_email ?? "RecoverAI"}</td>
                  <td data-label="Détail">{details(e)}{typeof e.details.incident_id === "number" && <> <Link to={`/incidents/${e.details.incident_id}`}>Voir l'incident</Link></>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pager {...data} onChange={setOffset} />}
    </>
  );
}

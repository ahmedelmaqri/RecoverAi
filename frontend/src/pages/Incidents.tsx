import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { Alert, Incident, Page } from "../api";
import { Empty, Loading, PageHead, Pager, Problem, Status } from "../components/ui";
import { useApi, useNow } from "../hooks";
import { date, duration, INCIDENT_STATUS } from "../labels";

const LIMIT = 20;

export function Incidents() {
  const [params, setParams] = useSearchParams();
  const warnings = params.get("view") === "cpu";
  const filter = warnings ? "cpu" : params.get("open_only") === "true" ? "open" : params.get("status") ?? "";
  const query = filter === "open" ? "open_only=true" : "status=" + encodeURIComponent(filter);
  const [offset, setOffset] = useState(0);
  const now = useNow(5000);
  const { data, error } = useApi<Page<Incident>>(warnings ? null : `/incidents?${query}&limit=${LIMIT}&offset=${offset}`, 5000);

  return (
    <>
      <PageHead title="Incidents">
        <div className="switch" role="group" aria-label="Filtrer">
          {[["", "Tous"], ["open", "En cours"], ["cpu", "Alertes CPU"], ["MAINTENANCE", "Maintenance"], ["OBSOLETE", "Obsolètes"]].map(([value, label]) => (
            <button key={value} aria-pressed={filter === value} onClick={() => {
              setParams(value === "cpu" ? { view: "cpu" } : value === "open" ? { open_only: "true" } : value ? { status: value } : {});
              setOffset(0);
            }}>
              {label}
            </button>
          ))}
        </div>
      </PageHead>
      {warnings ? <CpuWarnings /> : <>
      <Problem error={error} />
      {!data ? !error && <Loading /> : data.items.length === 0 ? (
        <Empty>{filter ? "Aucun incident pour ce filtre." : "Aucun incident enregistré."}</Empty>
      ) : (
        <div className="scroll">
          <table className="responsive">
            <thead><tr><th>Incident</th><th>Application</th><th>État</th><th>Détecté</th><th className="num">Durée</th><th className="num">Alertes</th></tr></thead>
            <tbody>
              {data.items.map((i) => (
                <tr key={i.id}>
                  <td><Link to={`/incidents/${i.id}`}>{i.title}</Link></td>
                  <td data-label="Application">{i.application}</td>
                  <td data-label="État"><Status value={INCIDENT_STATUS[i.status]} /></td>
                  <td data-label="Détecté" className="nowrap">{date(i.detected_at)}</td>
                  <td data-label="Durée" className="num nowrap">{duration(((i.resolved_at || i.closed_at ? Date.parse((i.resolved_at ?? i.closed_at)!) : now) - Date.parse(i.detected_at)) / 1000)}</td>
                  <td data-label="Alertes" className="num">{i.alert_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pager {...data} onChange={setOffset} />}
      </>}
    </>
  );
}

function CpuWarnings() {
  const [offset, setOffset] = useState(0);
  const { data, error } = useApi<Page<Alert>>(`/alerts?cpu_warnings=true&limit=${LIMIT}&offset=${offset}`, 15000);
  return (
    <>
      <p className="muted">Historique des hausses inhabituelles à partir de 40 % de CPU.
        Un incident CPU s’ouvre si la consommation dépasse 80 % pendant au moins 60 secondes.</p>
      <Problem error={error} />
      {!data ? !error && <Loading /> : !data.items.length ? <Empty>Aucune alerte CPU enregistrée.</Empty> : (
        <div className="scroll">
          <table className="responsive">
            <thead><tr><th>Alerte CPU</th><th>Détectée</th></tr></thead>
            <tbody>
              {data.items.map(a => (
                <tr key={a.id}><td>{a.message}</td><td data-label="Détectée">{date(a.detected_at)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pager {...data} onChange={setOffset} />}
    </>
  );
}

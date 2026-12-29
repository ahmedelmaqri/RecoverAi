import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { Incident, Page } from "../api";
import { Empty, Loading, PageHead, Pager, Problem, Status } from "../components/ui";
import { useApi, useNow } from "../hooks";
import { date, duration, INCIDENT_STATUS } from "../labels";

const LIMIT = 20;

export function Incidents() {
  const [params, setParams] = useSearchParams();
  const filter = params.get("open_only") === "true" ? "open" : params.get("status") ?? "";
  const query = filter === "open" ? "open_only=true" : "status=" + encodeURIComponent(filter);
  const [offset, setOffset] = useState(0);
  const now = useNow(5000);
  const { data, error } = useApi<Page<Incident>>(`/incidents?${query}&limit=${LIMIT}&offset=${offset}`, 5000);

  return (
    <>
      <PageHead title="Incidents">
        <div className="switch" role="group" aria-label="Filtrer">
          {[["", "Tous"], ["open", "En cours"], ["MAINTENANCE", "Maintenance"], ["OBSOLETE", "Obsolètes"]].map(([value, label]) => (
            <button key={value} aria-pressed={filter === value} onClick={() => {
              setParams(value === "open" ? { open_only: "true" } : value ? { status: value } : {});
              setOffset(0);
            }}>
              {label}
            </button>
          ))}
        </div>
      </PageHead>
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
    </>
  );
}

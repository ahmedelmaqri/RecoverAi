import { useState } from "react";
import { Link } from "react-router-dom";
import type { Incident, Page } from "../api";
import { Empty, Loading, PageHead, Pager, Problem, Status } from "../components/ui";
import { useApi, useNow } from "../hooks";
import { date, duration, INCIDENT_STATUS } from "../labels";

const LIMIT = 20;

export function Incidents() {
  const [openOnly, setOpenOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const now = useNow(5000);
  const { data, error } = useApi<Page<Incident>>(`/incidents?open_only=${openOnly}&limit=${LIMIT}&offset=${offset}`, 5000);

  return (
    <>
      <PageHead title="Incidents">
        <div className="switch" role="group" aria-label="Filtrer">
          {[false, true].map((value) => (
            <button key={String(value)} aria-pressed={openOnly === value} onClick={() => { setOpenOnly(value); setOffset(0); }}>
              {value ? "En cours" : "Tous"}
            </button>
          ))}
        </div>
      </PageHead>
      <Problem error={error} />
      {!data ? !error && <Loading /> : data.items.length === 0 ? (
        <Empty>{openOnly ? "Aucun incident en cours." : "Aucun incident enregistré."}</Empty>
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
                  <td data-label="Durée" className="num nowrap">{duration(((i.resolved_at ? Date.parse(i.resolved_at) : now) - Date.parse(i.detected_at)) / 1000)}</td>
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

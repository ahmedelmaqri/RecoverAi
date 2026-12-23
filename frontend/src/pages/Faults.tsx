import { useState } from "react";
import { post, type ChaosRun, type Page, type Scenario } from "../api";
import { Empty, Loading, PageHead, Pager, Problem, Section, Status } from "../components/ui";
import { useAction, useApi, useUser } from "../hooks";
import { cause, date, duration, RUN_STATUS } from "../labels";

export function Faults() {
  const admin = useUser().role === "admin";
  const [offset, setOffset] = useState(0);
  const scenarios = useApi<Scenario[]>("/chaos/scenarios");
  const runs = useApi<Page<ChaosRun>>(`/chaos/runs?limit=15&offset=${offset}`, 4000);
  const { busy, error, run } = useAction();
  const active = runs.data?.items.some((r) => ["pending", "running"].includes(r.status)) ?? false;

  return (
    <>
      <PageHead title="Pannes de test" />
      <p className="lead">Provoquez une vraie panne sur l'application de laboratoire pour voir RecoverAI réagir. Seuls les conteneurs autorisés peuvent être visés, une panne à la fois.</p>
      <Problem error={error ?? scenarios.error} />
      {!scenarios.data ? <Loading /> : (
        <ul className="actions">
          {scenarios.data.map((s) => (
            <li key={s.code}>
              <div>
                <p><b>{s.name}</b></p>
                <p className="muted small">{s.description} Dure de {duration(s.min_duration_seconds)} à {duration(s.max_duration_seconds)}.</p>
              </div>
              {admin && <button className="btn" disabled={busy || active} aria-label={`Provoquer : ${s.name}`} onClick={() => void run(() => post("/chaos/runs", { scenario_code: s.code })).then(() => runs.reload())}>Provoquer</button>}
            </li>
          ))}
        </ul>
      )}
      <Section title="Pannes provoquées">
        {!runs.data ? <Loading /> : runs.data.items.length === 0 ? <Empty>Aucune panne provoquée.</Empty> : (
          <div className="scroll">
            <table className="responsive">
              <thead><tr><th>Panne</th><th>Conteneur</th><th>État</th><th>Début</th><th className="num">Durée</th></tr></thead>
              <tbody>
                {runs.data.items.map((r) => (
                  <tr key={r.id}>
                    <td>{cause(r.label)}</td>
                    <td data-label="Conteneur">{r.container_name}</td>
                    <td data-label="État"><Status value={RUN_STATUS[r.status]} /></td>
                    <td data-label="Début" className="nowrap">{date(r.fault_started_at ?? r.created_at)}</td>
                    <td data-label="Durée" className="num nowrap">{r.fault_started_at && r.fault_ended_at ? duration((Date.parse(r.fault_ended_at) - Date.parse(r.fault_started_at)) / 1000) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {runs.data && <Pager {...runs.data} onChange={setOffset} />}
      </Section>
    </>
  );
}

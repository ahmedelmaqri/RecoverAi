import { useState } from "react";
import { patch, post, type Application, type ApplicationDetail, type Container, type Environment, type Page } from "../api";
import { Empty, Loading, PageHead, Problem, Section, Status } from "../components/ui";
import { useAction, useApi, useUser } from "../hooks";
import { APP_STATUS, CONTAINER_STATE, ENVIRONMENT } from "../labels";

export function Applications() {
  const admin = useUser().role === "admin";
  const { data, error, reload } = useApi<Page<Application>>("/infrastructure/applications?limit=100", 15000);
  const environments = useApi<Environment[]>("/environments");
  const { busy, error: failed, run } = useAction();
  const [found, setFound] = useState<string | null>(null);

  const scan = () => run(async () => {
    const s = await post<{ applications_created: number; containers_created: number }>("/discovery/scan");
    setFound(s.applications_created ? `${s.applications_created} nouvelle(s) application(s), ${s.containers_created} conteneur(s).` : "Aucune nouvelle application.");
    await reload();
  });

  if (!data) return error ? <Problem error={error} /> : <Loading />;
  const by = (status: string) => data.items.filter((a) => a.status === status);
  return (
    <>
      <PageHead title="Applications">
        {admin && <button className="btn" disabled={busy} onClick={() => void scan()}>{busy ? "Recherche…" : "Rechercher dans Docker"}</button>}
      </PageHead>
      {found && <p role="status">{found}</p>}
      <Problem error={failed} />
      {data.items.length === 0 && <Empty>Aucune application trouvée. Lancez une recherche dans Docker.</Empty>}
      {by("VALIDATED").map((a) => <Validated key={a.id} id={a.id} admin={admin} />)}
      {by("PENDING").length > 0 && (
        <Section title="À valider">
          <p className="muted">RecoverAI ne surveille rien sans l'accord d'un Admin.</p>
          <ul className="list">
            {by("PENDING").map((a) => <Pending key={a.id} app={a} admin={admin} environments={environments.data ?? []} onDone={() => void reload()} />)}
          </ul>
        </Section>
      )}
      {by("REJECTED").length + by("INACTIVE").length > 0 && (
        <Section title="Écartées">
          <ul className="list">
            {[...by("REJECTED"), ...by("INACTIVE")].map((a) => <li key={a.id}><span>{a.name}</span><Status value={APP_STATUS[a.status]} /></li>)}
          </ul>
        </Section>
      )}
    </>
  );
}

function Pending({ app, admin, environments, onDone }: { app: Application; admin: boolean; environments: Environment[]; onDone: () => void }) {
  const [environment, setEnvironment] = useState(app.environment.id);
  const { busy, error, run } = useAction();
  const decide = (decision: "approve" | "reject") =>
    void run(() => post(`/discovery/${app.id}/validate`, { decision, environment_id: environment })).then((ok) => ok && onDone());
  return (
    <li className="two">
      <span><b>{app.name}</b> <span className="muted">{app.container_count} conteneur{app.container_count > 1 ? "s" : ""}</span></span>
      {admin && (
        <span className="row">
          <select aria-label={`Environnement de ${app.name}`} value={environment} onChange={(e) => setEnvironment(Number(e.target.value))}>
            {environments.map((e) => <option key={e.id} value={e.id}>{ENVIRONMENT[e.name] ?? e.name}</option>)}
          </select>
          <button className="btn" disabled={busy} aria-label={`Valider ${app.name}`} onClick={() => decide("approve")}>Valider</button>
          <button className="btn" disabled={busy} aria-label={`Rejeter ${app.name}`} onClick={() => decide("reject")}>Rejeter</button>
        </span>
      )}
      <Problem error={error} />
    </li>
  );
}

const RIGHTS: [keyof Pick<Container, "is_monitored" | "is_remediation_allowed" | "is_chaos_target" | "maintenance">, string][] = [
  ["is_monitored", "Surveiller"], ["is_remediation_allowed", "Réparer"], ["is_chaos_target", "Pannes de test"],
  ["maintenance", "Maintenance"],
];

function Validated({ id, admin }: { id: number; admin: boolean }) {
  const { data, reload } = useApi<ApplicationDetail>(`/infrastructure/applications/${id}`, 15000);
  const { busy, error, run } = useAction();
  if (!data) return null;
  return (
    <Section title={data.name} aside={<span className="muted">{ENVIRONMENT[data.environment.name] ?? data.environment.name}</span>}>
      <div className="scroll">
        <table className="responsive">
          <thead><tr><th>Conteneur</th><th>État</th>{RIGHTS.map(([, label]) => <th key={label} className="center">{label}</th>)}</tr></thead>
          <tbody>
            {data.containers.filter((c) => c.state !== "removed").map((c) => (
              <tr key={c.id}>
                <td>{c.name}<br /><span className="muted small">{c.image}</span></td>
                <td data-label="État"><Status value={CONTAINER_STATE[c.state]} /></td>
                {RIGHTS.map(([key, label]) => (
                  <td data-label={label} key={key} className="center">
                    <input type="checkbox" checked={c[key]} disabled={!admin || busy || (key === "maintenance" ? !c.is_monitored : c.maintenance)} aria-label={`${label} : ${c.name}`}
                      onChange={(e) => { const checked = e.target.checked; void run(() => patch(`/infrastructure/containers/${c.id}`, { [key]: checked })).then(() => reload()); }} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Problem error={error} />
    </Section>
  );
}

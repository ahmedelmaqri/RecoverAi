import { Link } from "react-router-dom";
import type { Application, Incident, Overview as Row, Page, Remediation } from "../api";
import { Empty, Loading, Problem, Section, Status } from "../components/ui";
import { useApi, useNow, useUser } from "../hooks";
import { BASELINE, CONTAINER_STATE, date, duration, ENVIRONMENT, INCIDENT_STATUS, number, REMEDIATION_STATUS } from "../labels";

const STALE_MS = 60_000;

export function Overview() {
  const user = useUser();
  const now = useNow(5000);
  const apps = useApi<Page<Application>>("/infrastructure/applications?limit=100", 15000);
  const rows = useApi<Row[]>("/monitoring/overview", 5000);
  const open = useApi<Page<Incident>>("/incidents?open_only=true&limit=20", 5000);
  const repairs = useApi<Page<Remediation>>("/remediations?limit=8", 5000);

  if (!apps.data || !rows.data || !open.data)
    return apps.error || rows.error || open.error ? <Problem error={apps.error ?? rows.error ?? open.error} /> : <Loading />;

  const validated = apps.data.items.filter((a) => a.status === "VALIDATED");
  const pending = apps.data.items.filter((a) => a.status === "PENDING");
  const count = open.data.total;
  const stale = rows.data.length > 0 && rows.data.every((r) => !r.latest_sample || now - Date.parse(r.latest_sample.collected_at) > STALE_MS);

  const headline = count > 0 ? `${count} incident${count > 1 ? "s" : ""} en cours`
    : !rows.data.length ? "Aucune application surveillée"
    : stale ? "Mesures interrompues" : "Tout fonctionne";
  const tone = count > 0 ? "bad" : stale || !rows.data.length ? "warn" : "ok";

  return (
    <>
      <header className={`headline ${tone}`}>
        <h1>{headline}</h1>
        <p>
          {stale ? "Aucune mesure reçue depuis plus d'une minute. Vérifiez le worker de collecte."
            : rows.data.length ? `${rows.data.length} conteneurs surveillés dans ${validated.length} application${validated.length > 1 ? "s" : ""}, mesurés toutes les 15 s.`
            : "Validez une application pour commencer la surveillance."}
        </p>
        {user.role === "admin" && pending.length > 0 && (
          <Link to="/applications">{pending.length} application{pending.length > 1 ? "s" : ""} à valider</Link>
        )}
      </header>

      {count > 0 && (
        <Section title="Incidents en cours">
          <ul className="list">
            {open.data.items.map((i) => (
              <li key={i.id}>
                <Link to={`/incidents/${i.id}`}>{i.title}</Link>
                <Status value={INCIDENT_STATUS[i.status]} />
                <span className="muted num">{duration((now - Date.parse(i.detected_at)) / 1000)}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {validated.map((app) => {
        const containers = rows.data!.filter((r) => r.application_id === app.id);
        return (
          <Section key={app.id} title={app.name} aside={<span className="muted">{ENVIRONMENT[app.environment.name] ?? app.environment.name}</span>}>
            {containers.length === 0 ? <Empty>Aucun conteneur surveillé dans cette application.</Empty> : (
              <div className="scroll">
                <table>
                  <thead>
                    <tr><th>Conteneur</th><th>État</th><th className="num">Processeur</th><th className="num">Mémoire</th><th className="num">Réponse</th><th>Référence</th></tr>
                  </thead>
                  <tbody>
                    {containers.map((c) => {
                      const s = c.latest_sample;
                      const check = c.latest_health_check;
                      const failing = s?.state === "running" && (s.health === "unhealthy" || check?.success === false);
                      return (
                        <tr key={c.container_id}>
                          <td>{c.name}</td>
                          <td>{!s?.state ? <Status value={["Pas de mesure", "idle"]} /> : failing ? <Status value={["En marche, ne répond pas", "warn"]} /> : <Status value={CONTAINER_STATE[s.state]} />}</td>
                          <td className="num">{s?.cpu_percent == null ? "—" : `${number(s.cpu_percent)} %`}</td>
                          <td className="num">{s?.memory_percent == null ? "—" : `${number(s.memory_percent)} %`}</td>
                          <td className="num">{!check ? "—" : check.success ? `${number(check.latency_ms, 0)} ms` : "Échec"}</td>
                          <td className="muted">{BASELINE[c.baseline_state].replace("Référence ", "").replace(/^./, (l) => l.toUpperCase())}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
        );
      })}

      <Section title="Dernières réparations">
        {!repairs.data ? <Loading /> : repairs.data.items.length === 0 ? <Empty>Aucune réparation pour l'instant.</Empty> : (
          <ul className="list">
            {repairs.data.items.map((r) => (
              <li key={r.id}>
                <Link to={`/incidents/${r.incident_id}`}>{r.action_name} {r.container_name}</Link>
                <Status value={REMEDIATION_STATUS[r.status]} />
                <span className="muted num">{date(r.requested_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}

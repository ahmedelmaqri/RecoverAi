import { fresh } from "../topology";
import { useState } from "react";
import { Icon } from "../components/Brand";
import { Resources } from "../components/Resources";
import { Link } from "react-router-dom";
import type { Application, Incident, Overview as Row, Page, Preferences, Remediation } from "../api";
import { Empty, Loading, Problem, Section, Status } from "../components/ui";
import { useApi, useAction, useNow, useUser } from "../hooks";
import { type Tone, BASELINE, CONTAINER_STATE, date, duration, time, ENVIRONMENT, INCIDENT_STATUS, number, REMEDIATION_STATUS } from "../labels";

function state(row: Row, now: number, interval: number): [string, Tone] {
  if (row.maintenance) return ["Maintenance", "warn"];
  const sample = row.latest_sample;
  const check = row.latest_health_check;
  if (!sample) return ["Pas de mesure", "idle"];
  if (!fresh(sample.collected_at, now, interval)) return ["Mesure ancienne", "warn"];
  if (sample.status === "error" || !sample.state) return ["Échec de collecte", "warn"];
  if (sample.state !== "running") return CONTAINER_STATE[sample.state] ?? ["Inconnu", "idle"];
  if (sample.health === "unhealthy" || check?.success === false) return ["En marche, ne répond pas", "bad"];
  if (check && !fresh(check.checked_at, now, interval)) return ["Contrôle ancien", "warn"];
  if (sample.health === "starting") return ["Démarrage", "warn"];
  if (check && Object.values(check.dependencies ?? {}).some(v => String(v).toLowerCase() !== "up"))
    return ["Dépendance à vérifier", "warn"];
  if (sample.status !== "ok") return ["Mesure partielle", "warn"];
  return CONTAINER_STATE.running;
}

function usage(value: number | null | undefined, threshold: number) {
  if (value == null) return "—";
  const label = number(value) + " %";
  return value > threshold ? <span className="status warn" title={"Seuil dépassé (" + threshold + " %)"}>{label}</span> : label;
}

export function Overview({ preferences }: { preferences: Preferences | null }) {
  const interval = preferences?.collection_interval_seconds ?? 15;
  const user = useUser();
  const [revision, setRevision] = useState(0);
  const refresh = useAction();
  const now = useNow(5000);
  const apps = useApi<Page<Application>>("/infrastructure/applications?limit=100", 15000);
  const rows = useApi<Row[]>("/monitoring/overview", 5000);
  const open = useApi<Page<Incident>>("/incidents?open_only=true&limit=5", 5000);
  const repairs = useApi<Page<Remediation>>("/remediations?limit=8", 5000);

  if (!apps.data || !rows.data || !open.data)
    return apps.error || rows.error || open.error ? <Problem error={apps.error ?? rows.error ?? open.error} /> : <Loading />;

  const validated = apps.data.items.filter((a) => a.status === "VALIDATED");
  const pending = apps.data.items.filter((a) => a.status === "PENDING");
  const count = open.data.total;
  const stale = (stamp: string) => !fresh(stamp, now, interval);
  const delayed = rows.data.filter(r => !r.latest_sample || stale(r.latest_sample.collected_at));
  const latest = Math.max(0, ...rows.data.map(r => Date.parse(r.latest_sample?.collected_at ?? "") || 0));
  const healthy = rows.data.filter(r => state(r, now, interval)[1] === "ok");
  const latencies = rows.data.flatMap(r => {
    const c = r.latest_health_check;
    return c?.success && !stale(c.checked_at) && c.latency_ms != null ? [c.latency_ms] : [];
  });
  const average = latencies.length ? latencies.reduce((a, b) => a + b, 0) / latencies.length : null;
  const error = apps.error ?? rows.error ?? open.error;
  const maintenance = rows.data.filter(r => r.maintenance);
  const confirmed = rows.data.every(r =>
    !r.open_incident_ids.length && (r.latest_sample?.health === "healthy" || r.latest_health_check?.success === true)
  );
  const status = count ? "Incident en cours" : error ? "Connexion interrompue"
    : maintenance.length ? "Maintenance" : !rows.data.length ? "En attente" : delayed.length ? "Mesures incomplètes"
    : healthy.length !== rows.data.length || !confirmed ? "À vérifier" : "Opérationnel";
  const reload = () => void refresh.run(async () => {
    await Promise.all([apps.reload(), rows.reload(), open.reload(), repairs.reload()]);
    setRevision(n => n + 1);
  });

  return (
    <>
      <header className="page-head headline">
        <div className="row">
          <h1>Vue d’ensemble</h1>
          <Status value={[status, count ? "bad" : status === "Opérationnel" ? "ok" : "warn"]} />
        </div>
        <div className="row muted small">
          {latest > 0 && <span>Dernière mesure à {time(latest)}</span>}
          <button className="icon-btn refresh" title="Actualiser" aria-label="Actualiser" onClick={reload} disabled={refresh.busy}><Icon name="refresh" size={16} /></button>
        </div>
      </header>
      <Problem error={error} />
      {maintenance.length > 0 && <Link className="notice" to="/applications">Maintenance en cours · {maintenance.map(r => r.name).join(", ")}</Link>}
      {delayed.length > 0 && <p className="notice">Mesures absentes ou anciennes pour {delayed.map(r => r.name).join(", ")}. Vérifiez le worker de collecte.</p>}
      {user.role === "admin" && pending.length > 0 && (
        <Link className="notice" to="/applications">{pending.length} application{pending.length > 1 ? "s" : ""} à valider <Icon name="arrow" size={16} /></Link>
      )}
      <div className="statistics">
        <Link to="/applications">
          <span className="tile-icon"><Icon name="layers" size={22} /></span>
          <div>Applications validées<strong>{validated.length}</strong></div>
        </Link>
        <a href="#containers">
          <span className="tile-icon green"><Icon name="box" size={22} /></span>
          <div>Conteneurs sains<strong>{healthy.length} <small>/ {rows.data.length}</small></strong></div>
        </a>
        <Link to="/incidents?open_only=true">
          <span className="tile-icon amber"><Icon name="incident" size={22} /></span>
          <div>Incidents ouverts<strong>{count}</strong></div>
        </Link>
        <div title="Moyenne des derniers contrôles HTTP réussis de moins d’une minute">
          <span className="tile-icon purple"><Icon name="pulse" size={22} /></span>
          <div>Latence moyenne<strong>{average != null ? <>{number(average, 0)} <small>ms</small></> : "—"}</strong></div>
        </div>
      </div>

      {count > 0 && (
        <Section title="Incidents en cours" aside={
          <Link to="/incidents?open_only=true">
            {count === 1 ? "Voir l’incident" : `Voir les ${count} incidents`} →
          </Link>
        }>
          <ul className="list">
            {open.data.items.map((i) => (
              <li key={i.id}>
                <Link to={`/incidents/${i.id}`}>
                  {i.severity === "critical" && <span className="status bad">Critique</span>} {i.title}
                </Link>
                <Status value={INCIDENT_STATUS[i.status]} />
                <span className="muted num">{duration((now - Date.parse(i.detected_at)) / 1000)}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {status === "Opérationnel" && (
        <p className="verdict ok" role="status">Tous les services surveillés sont opérationnels.</p>
      )}

      <Resources rows={rows.data} now={now} revision={revision} />
      <div id="containers">
        {!validated.length && <Section title="Conteneurs">
          <Empty>Aucune application validée. <Link to="/applications">Voir les applications</Link></Empty>
        </Section>}
        {validated.map((app) => {
          const containers = rows.data!.filter((r) => r.application_id === app.id);
          return (
            <Section key={app.id} title={app.name} aside={<span className="env">{ENVIRONMENT[app.environment.name] ?? app.environment.name}</span>}>
              {containers.length === 0 ? <Empty>Aucun conteneur surveillé dans cette application.</Empty> : (
                <div className="scroll">
                  <table className="responsive">
                    <thead>
                      <tr><th>Conteneur</th><th>État</th><th className="num">Processeur</th><th className="num">Mémoire</th><th className="num">Réponse</th><th>Référence</th></tr>
                    </thead>
                    <tbody>
                      {containers.map((c) => {
                        const s = c.latest_sample;
                        const check = c.latest_health_check;

                        return (
                          <tr key={c.container_id}>
                            <td><span className="container-name"><Icon name="box" size={17} />{c.name}</span></td>
                            <td data-label="État"><Status value={state(c, now, interval)} /></td>
                            <td data-label="Processeur" className="num">{usage(s?.cpu_percent, preferences?.cpu_threshold ?? 90)}</td>
                            <td data-label="Mémoire" className="num">{usage(s?.memory_percent, preferences?.memory_threshold ?? 90)}</td>
                            <td data-label="Réponse" className="num">{!check || stale(check.checked_at) ? "—" : !check.success ? "Échec" : check.latency_ms == null ? "—" : `${number(check.latency_ms, 0)} ms`}</td>
                            <td data-label="Référence" className="muted">{BASELINE[c.baseline_state].replace("Référence ", "").replace(/^./, (l) => l.toUpperCase())}</td>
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
      </div>
      <Section title="Dernières réparations">
        {repairs.error ? <Problem error={repairs.error} /> : !repairs.data ? <Loading /> : repairs.data.items.length === 0 ? <Empty><Icon name="wrench" size={18} /> Aucune réparation pour l’instant.</Empty> : (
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

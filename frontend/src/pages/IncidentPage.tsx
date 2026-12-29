import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  get, patch, post, type ApplicationDetail, type Approval, type ChaosRun, type Container, type Diagnosis,
  type IncidentDetail, type Metrics, type Page, type Recommendation, type Remediation,
} from "../api";
import { IncidentTimeline } from "../components/IncidentTimeline";
import { Decision } from "../components/Decision";
import { RecoveryTrace } from "../components/RecoveryTrace";
import { Empty, Loading, Problem, Section, Status } from "../components/ui";
import { useAction, useApi, useNow, useUser } from "../hooks";
import {
  cause, date, featureName, featureValue, INCIDENT_STATUS, number, REMEDIATION_STATUS, RISK, score, time,
} from "../labels";
import { matchingRun, performanceAlert, phases } from "../trace";

const MAX_SPAN = 30 * 60_000;
const OPEN_TO_REQUEST = ["DETECTED", "INVESTIGATING", "REOPENED"];
const LOCKED = ["REMEDIATING", "VERIFYING_RECOVERY"];
type CheckName = "target" | "service" | "http" | "metrics" | "errors";
const CHECK_LABELS: [CheckName, string][] = [
  ["target", "Conteneur réparé"], ["service", "Service"], ["http", "Réponse HTTP"], ["metrics", "Mesures"], ["errors", "Nouvelles erreurs"],
];

/** Mesures des conteneurs sur la période de l'incident, relues tant qu'il est en cours. */
function useMetrics(containers: Container[], from: number, to: number, live: boolean) {
  const [metrics, setMetrics] = useState<Record<number, Metrics>>({});
  const ids = containers.map((c) => c.id).join(",");
  const tick = live ? Math.floor(to / 5000) : Math.floor(to / 1000);
  useEffect(() => {
    if (!ids) return;
    let cancelled = false;
    const minutes = Math.ceil((to - from) / 60_000) + 1;
    const until = encodeURIComponent(new Date(to).toISOString());
    Promise.all(ids.split(",").map((id) => get<Metrics>(`/monitoring/containers/${id}/metrics?minutes=${minutes}&until=${until}`)))
      .then((all) => { if (!cancelled) setMetrics(Object.fromEntries(all.map((m) => [m.container_id, m]))); })
      .catch(() => undefined); // le reste de la page reste utile sans la courbe
    return () => { cancelled = true; };
  }, [ids, from, tick]);
  return metrics;
}

export function IncidentPage() {
  const { id } = useParams();
  const user = useUser();
  const now = useNow(1000);
  const [refresh, setRefresh] = useState(3000);
  const incident = useApi<IncidentDetail>(`/incidents/${id}`, refresh);
  const i = incident.data;
  const diagnosis = useApi<Diagnosis>(`/incidents/${id}/diagnosis`, refresh);
  const repairs = useApi<Page<Remediation>>(`/remediations?incident_id=${id}&limit=20`, refresh);
  const app = useApi<ApplicationDetail>(i ? `/infrastructure/applications/${i.application_id}` : null);
  const runs = useApi<Page<ChaosRun>>("/chaos/runs?limit=100", refresh);
  const recommendations = useApi<Recommendation[]>(i && OPEN_TO_REQUEST.includes(i.status) ? `/incidents/${id}/recommendations` : null, 10000);
  const pending = i?.status === "AWAITING_APPROVAL" && user.role === "admin";
  const approvals = useApi<Page<Approval>>(pending ? "/approvals?status=PENDING&limit=100" : null, refresh);

  const over = !!i && ["RESOLVED", "CLOSED", "OBSOLETE", "MAINTENANCE"].includes(i.status);
  useEffect(() => setRefresh(over ? 30000 : 3000), [over]);

  const containers = useMemo(() => (app.data?.containers ?? []).filter((c) => c.is_monitored), [app.data]);
  const measured = i && performanceAlert(i);
  const service = containers.find(c => c.id === measured?.container_id)
    ?? containers.find((c) => i?.alerts.some((a) => a.container_id === c.id && ["latency_ms", "ENDPOINT_UNREACHABLE", "HTTP_ERROR", "DEPENDENCY_DOWN"].includes(a.code)))
    ?? containers.find((c) => /api|web|app/.test(c.service_name ?? "")) ?? containers[0] ?? null;
  const remediation = repairs.data?.items[0] ?? null;
  const run = i ? matchingRun(i, runs.data?.items ?? [], containers.map((c) => c.id)) : null;
  const steps = i ? phases(i, diagnosis.data, remediation, run, now) : [];
  const from = i ? Math.min(Date.parse(i.detected_at), steps[0]?.from ?? Infinity) - 90_000 : now - 60_000;
  const end = steps.length ? steps[steps.length - 1].to + (over ? 45_000 : 0) : now;
  const to = Math.max(from + 60_000, Math.min(end, now, from + MAX_SPAN));
  const metrics = useMetrics(containers, from, to, !over);

  if (!i) return incident.error ? <Problem error={incident.error} /> : <Loading />;
  const reload = () => { void incident.reload(); void repairs.reload(); void approvals.reload(); void recommendations.reload(); };
  const approval = approvals.data?.items.find((a) => a.remediation.incident_id === i.id);
  const d = diagnosis.data;
  const repeated = new Map(i.alerts.filter(a => a.code === "REPEATED_FAILURE").map(a => [a.container_id, a]));

  return (
    <>
      <header className="page-head incident-head">
        <div>
          <p className="crumb"><Link to="/incidents">Incidents</Link> / n° {i.id}</p>
          <h1>{d && !d.uncertain ? cause(d.cause) : i.title}</h1>
          <p className="muted">{i.application}, détecté le {date(i.detected_at)}{d && !d.uncertain && <>. Première alerte : {i.title}</>}</p>
        </div>
        <Status value={INCIDENT_STATUS[i.status]} />
      </header>

      {i.status === "OBSOLETE" && <p className="notice">Les conteneurs concernés ont été remplacés. Cet incident reste dans l’historique sans compter comme une réparation.</p>}
      {i.status === "MAINTENANCE" && <p className="notice">Suivi suspendu. Un Admin peut terminer la maintenance dans Applications.</p>}
      {!over && Array.from(repeated.values()).map(a => (
        <p className="notice" role="alert" key={a.id}>
          {a.message} Les propositions automatiques sont suspendues pour ce conteneur.
        </p>
      ))}
      {approval && (
        <section className="callout">
          <h2>Votre décision est attendue</h2>
          <Decision approval={approval} onDone={reload} showCause={false} />
        </section>
      )}
      {i.status === "AWAITING_APPROVAL" && user.role !== "admin" && remediation && (
        <section className="callout">
          <h2>Un Admin doit approuver</h2>
          <p>{remediation.action_name} <b>{remediation.container_name}</b></p>
        </section>
      )}

      <RecoveryTrace phases={steps} cause={measured?.code ?? d?.cause ?? null} service={service} containers={containers} metrics={metrics} from={from} to={to} />
      {end > from + MAX_SPAN && <p className="muted">La courbe montre les 30 premières minutes.</p>}

      <IncidentTimeline key={i.id} incident={i} />
      <div className="columns">
        <div>
          <Section title="Diagnostic" aside={d?.model_version && <span className="muted">Random Forest</span>}>
            {!d ? <Empty>{over ? "Aucun diagnostic enregistré." : "Le diagnostic arrive environ 30 secondes après l'alerte."}</Empty> : <DiagnosisView d={d} />}
          </Section>
          <Section title="Alertes">
            <ul className="plain">
              {i.alerts.map((a) => (
                <li key={a.id}>
                  <time>{time(a.detected_at)}</time>
                  <span>{a.message}{a.low_confidence && <em className="muted"> Confiance faible : référence encore en apprentissage.</em>}</span>
                </li>
              ))}
            </ul>
          </Section>
        </div>
        <div>
          <Section title="Réparation">
            {repairs.data?.items.map((r) => <RepairView key={r.id} r={r} />)}
            {OPEN_TO_REQUEST.includes(i.status) && <Recommendations items={recommendations.data} incidentId={i.id} hasDiagnosis={!!d} onDone={reload} />}
            {!OPEN_TO_REQUEST.includes(i.status) && repairs.data?.items.length === 0 && <Empty>Aucune réparation demandée.</Empty>}
          </Section>
          <IncidentActions key={i.id} incident={i} onDone={reload} />
        </div>
      </div>
    </>
  );
}

function ModelFeatures({ features }: { features: Diagnosis["top_features"] }) {
  if (!features?.length) return null;
  return (
    <div className="model-features">
      <h3>Variables clés du modèle</h3>
      <p className="muted small">
        L’importance mesure le poids de chaque variable sur l’ensemble du modèle.
        La valeur observée concerne les deux minutes du diagnostic.
      </p>
      <table aria-label="Variables clés du modèle">
        <thead>
          <tr><th>Variable</th><th className="num">Valeur observée</th><th className="num">Importance globale</th></tr>
        </thead>
        <tbody>
          {features.map(({ feature, value, importance }) => (
            <tr key={feature}>
              <th scope="row" title={feature}>{featureName(feature)}</th>
              <td className="num">{featureValue(feature, value)}</td>
              <td className="num">{number(importance * 100, 2)} %</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DiagnosisView({ d }: { d: Diagnosis }) {
  const all = d.cause && d.score !== null ? [{ cause: d.cause, score: d.score }, ...d.alternatives] : [];
  return (
    <>
      {d.uncertain && (
        <p className="problem">
          {d.message}
          {d.score !== null && d.score < 0.5 && !d.message.includes("investigation manuelle") &&
            <strong> Cause incertaine — investigation manuelle recommandée.</strong>}
        </p>
      )}
      {all.length > 0 && (
        <>
          <ul className="scores">
            {all.map((c, index) => (
              <li key={c.cause} className={index === 0 && !d.uncertain ? "first" : ""}>
                <span>{cause(c.cause)}</span>
                <meter min={0} max={1} value={c.score} aria-label={`Score de ${cause(c.cause)}`} />
                <span className="num">{score(c.score)}</span>
              </li>
            ))}
          </ul>
          <p className="muted small">Score indicatif du modèle, ce n'est pas une probabilité.</p>
        </>
      )}
      {!!d.evidence.rules?.length && (
        <><h3>Ce qui a été observé</h3><ul className="bullets">{d.evidence.rules.map((r, k) => <li key={k}>{r.message}</li>)}</ul></>
      )}
      {!!d.evidence.anomalies?.length && (
        <><h3>Mesures anormales</h3><ul className="bullets">{d.evidence.anomalies.map((a, k) => <li key={k}>{a.message}</li>)}</ul></>
      )}
      <ModelFeatures features={d.top_features} />
      {!!d.evidence.logs?.length && (
        <details><summary>Extraits des logs ({d.evidence.logs.length})</summary><pre>{d.evidence.logs.join("\n")}</pre></details>
      )}
    </>
  );
}

function RepairView({ r }: { r: Remediation }) {
  const checks = r.verification?.checks ?? [];
  const names = CHECK_LABELS.filter(([key]) => checks.some((c) => c[key]));
  return (
    <article className="repair-card">
      <div className="repair-head">
        <span>{r.action_name} <b>{r.container_name}</b></span>
        <Status value={REMEDIATION_STATUS[r.status]} />
      </div>
      <p className="muted small">
        {r.origin === "policy" ? "Proposée automatiquement" : "Demandée par un utilisateur"} le {date(r.requested_at)}. {RISK[r.risk_level]}.
      </p>
      {r.error && <p className={r.status === "CANCELLED" ? "muted" : "problem"}>{r.error}</p>}
      {r.logs.length > 0 && <ul className="plain">{r.logs.map((l, k) => <li key={k}><time>{time(l.at)}</time><span>{l.message}</span></li>)}</ul>}
      {checks.length > 0 && (
        <div className="scroll">
          <table className="checks">
            <thead><tr><th>Contrôle</th>{checks.map((c) => <th key={c.at}>{time(c.at)}</th>)}</tr></thead>
            <tbody>
              {names.map(([key, label]) => (
                <tr key={key}>
                  <td>{label}</td>
                  {checks.map((c) => {
                    const ok = c[key]?.ok;
                    return <td key={c.at} className={ok ? "ok" : ok === false ? "bad" : "idle"}>{ok ? "Bon" : ok === false ? "Échec" : "—"}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}

function Recommendations({ items, incidentId, hasDiagnosis, onDone }: {
  items: Recommendation[] | null; incidentId: number; hasDiagnosis: boolean; onDone: () => void;
}) {
  const { busy, error, run } = useAction();
  if (!items) return <Loading />;
  if (!items.length) return <Empty>{hasDiagnosis ? "Aucune action du catalogue ne convient à cette cause. Examinez l'incident à la main." : "Les actions possibles s'afficheront avec le diagnostic."}</Empty>;
  return (
    <>
      <h3>Actions possibles</h3>
      <ul className="actions">
        {items.map((r) => (
          <li key={r.action_code + r.container_id}>
            <div>
              <p>{r.name} <b>{r.container_name}</b></p>
              <p className="muted small">
                {r.reason} {RISK[r.risk_level]}.
                {r.success_rate !== null && ` Réussie ${number(r.success_rate * 100, 0)} % du temps sur ${r.past_executions} essai${r.past_executions > 1 ? "s" : ""}.`}
              </p>
              {!r.available && <p className="small blocked">Impossible maintenant : {r.blocked_by.join(" ; ")}.</p>}
            </div>
            <button className="btn" disabled={busy || !r.available} onClick={() => void run(() =>
              post("/remediations", { incident_id: incidentId, action_code: r.action_code, container_id: r.container_id })).then(onDone)}>
              {r.requires_approval ? "Demander" : "Lancer"}
            </button>
          </li>
        ))}
      </ul>
      <Problem error={error} />
    </>
  );
}

function IncidentActions({ incident: i, onDone }: { incident: IncidentDetail; onDone: () => void }) {
  const { busy, error, run } = useAction();
  const [comment, setComment] = useState("");
  const change = (status: string) => void run(() => patch(`/incidents/${i.id}`, { status })).then(onDone);
  const send = (e: FormEvent) => {
    e.preventDefault();
    void run(() => post(`/incidents/${i.id}/comments`, { comment: comment.trim() })).then((ok) => { if (ok) setComment(""); onDone(); });
  };
  const moves: [string, string][] =
    i.status === "RESOLVED" ? [["CLOSED", "Fermer l'incident"], ["REOPENED", "Rouvrir"]]
    : i.status === "CLOSED" ? [["REOPENED", "Rouvrir"]]
    : i.status === "AWAITING_APPROVAL" ? [["INVESTIGATING", "Annuler la demande et examiner"]]
    : LOCKED.includes(i.status) || ["OBSOLETE", "MAINTENANCE"].includes(i.status) ? []
    : i.status === "INVESTIGATING" ? [["RESOLVED", "Marquer comme résolu"]]
    : [["INVESTIGATING", "Prendre en charge"], ["RESOLVED", "Marquer comme résolu"]];

  return (
    <Section title="Suivi de l’incident">
      <form className="comment" onSubmit={send}>
        <label htmlFor="comment">Ajouter un commentaire</label>
        <textarea id="comment" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
        <div className="row">
          <button className="btn" disabled={busy || !comment.trim()}>Commenter</button>
          {moves.map(([status, label]) => <button key={status} type="button" className="btn" disabled={busy} onClick={() => change(status)}>{label}</button>)}
        </div>
      </form>
      <Problem error={error} />
    </Section>
  );
}

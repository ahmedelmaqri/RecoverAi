import { useState } from "react";
import type { DetectionScore, DiagnosisScore, Results } from "../api";
import { EmptyPanel, Loading, PageHead, Problem, Section } from "../components/ui";
import { useApi } from "../hooks";
import { cause, date, number, score } from "../labels";

const percent = (v: number) => `${number(v * 100)}\u00a0%`;

export function ResultsPage() {
  const { data, error } = useApi<Results>("/ml/results");
  if (!data) return error ? <Problem error={error} /> : <Loading />;
  const { evaluation: e, recovery: r, baseline_b0: b0 } = data;
  return (
    <>
      <PageHead title="Résultats mesurés" />
      {!e && !r && <EmptyPanel icon="chart" title="Aucun résultat disponible">Les scores de détection, les diagnostics et les délais de rétablissement apparaîtront après la première évaluation.</EmptyPanel>}
      {e && (
        <>
          {e.detection ? <>
          <p className="lead">Évalué {e.evaluated_at && `le ${date(e.evaluated_at)}`} sur des pannes que le modèle n'a jamais vues.</p>
          <Section title="Détection des pannes">
            <p className={`verdict ${e.detection.h1_met ? "ok" : "bad"}`}>
              Hypothèse H1 {e.detection.h1_met ? "atteinte" : "non atteinte"}.
              RecoverAI doit obtenir un F1 supérieur et produire moins de fausses alertes que les seuils fixes.
            </p>
            <DetectionTable ours={e.detection.recoverai} base={e.detection.b1_fixed_thresholds} />
          </Section>
          </> : <>
            <p className="lead">Diagnostic seul sur un CSV de laboratoire avec un nouveau découpage par panne.
              Les interventions ne peuvent pas être vérifiées sur cet export historique.</p>
            <p className="muted">Délai de détection (MTTD) · Non disponible{!r && " — Délai de rétablissement (MTTR) · Non disponible"}</p>
          </>}
          <Section title="Diagnostic de la cause">
            <DiagnosticTable diagnosis={e.diagnosis} />
            <p className={`verdict ${e.diagnosis.h2_met ? "ok" : "bad"}`}>
              Hypothèse H2 {e.diagnosis.h2_met ? "atteinte" : "non atteinte"} : macro-F1 de {score(e.diagnosis.random_forest.macro_f1)} pour un minimum de 0,750.
            </p>
            <Confusion forest={e.diagnosis.random_forest} rules={e.diagnosis.b1_rules} />
            <p className="muted small">À lire avec prudence : cinq pannes très distinctes, une seule application, une seule machine.</p>
          </Section>
        </>
      )}
      {r && <Recovery summary={r.summary} b0={b0} />}
    </>
  );
}

function DiagnosticTable({ diagnosis: d }: { diagnosis: NonNullable<Results["evaluation"]>["diagnosis"] }) {
  const forest = d.random_forest_per_fault;
  const rules = d.b1_rules_per_fault;
  return (
    <div className="scroll">
      <table className="compact">
        <caption>{d.train_windows != null && `${d.train_windows} fenêtres d’entraînement et `}{d.test_windows} fenêtres de test</caption>
        <thead><tr><th>Mesure</th><th className="num">Random Forest</th><th className="num">Règles fixes B1</th></tr></thead>
        <tbody>
          <tr><th scope="row">Exactitude (accuracy)</th><td className="num">{percent(d.random_forest.accuracy)}</td><td className="num">{percent(d.b1_rules.accuracy)}</td></tr>
          <tr><th scope="row">Macro-F1</th><td className="num">{percent(d.random_forest.macro_f1)}</td><td className="num">{percent(d.b1_rules.macro_f1)}</td></tr>
          {forest && rules && <tr><th scope="row">Pannes bien diagnostiquées</th>
            <td className="num">{forest.correct}/{forest.faults}</td><td className="num">{rules.correct}/{rules.faults}</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function DetectionTable({ ours, base }: { ours: DetectionScore; base: DetectionScore }) {
  const rows: [string, (s: DetectionScore) => string][] = [
    ["Pannes détectées", (s) => `${s.tp} sur ${s.tp + s.fn}`],
    ["Fausses alertes", (s) => String(s.fp)],
    ["Précision", (s) => percent(s.tp / Math.max(1, s.tp + s.fp))],
    ["Rappel", (s) => percent(s.recall)],
    ["F1", (s) => score(s.f1)],
    ["Délai de détection moyen (MTTD)", (s) => (s.mttd_seconds === null ? "—" : `${number(s.mttd_seconds)} s`)],
  ];
  return (
    <div className="scroll">
      <table className="compact">
        <thead><tr><th>Mesure</th><th className="num">RecoverAI</th><th className="num">Seuils fixes (B1)</th></tr></thead>
        <tbody>{rows.map(([label, f]) => <tr key={label}><td>{label}</td><td className="num"><b>{f(ours)}</b></td><td className="num">{f(base)}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

function Confusion({ forest, rules }: { forest: DiagnosisScore; rules: DiagnosisScore }) {
  const [useForest, setUseForest] = useState(true);
  const m = useForest ? forest : rules;
  return (
    <>
      <div className="switch" role="group" aria-label="Modèle affiché">
        <button aria-pressed={useForest} onClick={() => setUseForest(true)}>Random Forest ({score(forest.macro_f1)})</button>
        <button aria-pressed={!useForest} onClick={() => setUseForest(false)}>Règles fixes B1 ({score(rules.macro_f1)})</button>
      </div>
      <div className="scroll">
        <table className="matrix">
          <caption>Matrice de confusion, en fenêtres de 2 minutes. Lignes : vraie cause. Colonnes : cause trouvée.</caption>
          <thead><tr><th />{m.labels.map((l) => <th key={l} scope="col">{cause(l)}</th>)}<th scope="col">F1</th></tr></thead>
          <tbody>
            {m.labels.map((label, i) => {
              const total = m.confusion_matrix[i].reduce((a, b) => a + b, 0);
              return (
                <tr key={label}>
                  <th scope="row">{cause(label)}</th>
                  {m.confusion_matrix[i].map((n, j) => (
                    <td key={j} className={n === 0 ? "zero" : i === j ? "hit" : "miss"} style={n ? { ["--share" as string]: `${Math.round((n / total) * 100)}%` } : undefined}>{n}</td>
                  ))}
                  <td className="f1">{score(m.per_class[label].f1)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Recovery({ summary, b0 }: { summary: NonNullable<Results["recovery"]>["summary"]; b0: Results["baseline_b0"] }) {
  const rows = Object.entries(summary).filter(([label, b]) => label !== "TOTAL" && b.faults > 0);
  const total = summary.TOTAL;
  const max = Math.max(...rows.map(([, b]) => b.mttr_max_seconds ?? 0), 1);
  return (
    <Section title="Rétablissement automatique">
      <p className="verdict">
        {total.recovered} pannes rétablies sur {total.faults}
        {total.mttr_mean_seconds !== null && <>, en {number(total.mttr_mean_seconds, 0)} s en moyenne (MTTR)</>}.
      </p>
      <div className="scroll">
        <table>
          <thead><tr><th>Panne</th><th className="num">Rétablies</th><th className="num">MTTR moyen</th><th>Du plus rapide au plus lent, de 0 à {number(max, 0)} s</th></tr></thead>
          <tbody>
            {rows.map(([label, b]) => (
              <tr key={label}>
                <td>{cause(label)}</td>
                <td className="num">{b.recovered} sur {b.faults}</td>
                <td className="num">{b.mttr_mean_seconds === null ? "—" : `${number(b.mttr_mean_seconds)} s`}</td>
                <td>{b.mttr_mean_seconds !== null && (
                  <svg className="range" viewBox="0 0 100 10" preserveAspectRatio="none" role="img" aria-label={`De ${number(b.mttr_min_seconds)} à ${number(b.mttr_max_seconds)} secondes`}>
                    <rect x="0" y="4.5" width="100" height="1" className="rail" />
                    <rect x={(b.mttr_min_seconds! / max) * 100} y="2" width={Math.max(0.8, ((b.mttr_max_seconds! - b.mttr_min_seconds!) / max) * 100)} height="6" className="span" />
                  </svg>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        Le MTTR mesure le délai moyen entre le début de la panne et le rétablissement vérifié.
        {!b0 && " H3 non évaluée. Aucune campagne Docker (B0) terminée et comparable à cette campagne RecoverAI n’a été trouvée."}
      </p>
      {b0 && <Comparison ours={summary} b0={b0} />}
    </Section>
  );
}

const DB = "DEPENDENCY_DB_DOWN";

function Comparison({ ours, b0 }: { ours: NonNullable<Results["recovery"]>["summary"]; b0: NonNullable<Results["baseline_b0"]> }) {
  const base = b0.summary;
  const labels = Object.keys(ours).filter((label) => label !== "TOTAL" && ours[label].faults > 0 && base[label]?.faults > 0);
  // Critère du cahier : sur une base arrêtée, RecoverAI rétablit le service et « restart: always » échoue.
  const db = labels.includes(DB) ? { ours: ours[DB], base: base[DB] } : null;
  const met = db && db.ours.recovered === db.ours.faults && db.base.recovered === 0;
  const time = (v: number | null) => (v === null ? "—" : `${number(v)}\u00a0s`);
  return (
    <>
      <h3>Face au redémarrage automatique de Docker</h3>
      {db ? (
        <p className={`verdict ${met ? "ok" : "bad"}`}>
          Hypothèse H3 {met ? "atteinte" : "non atteinte"}. Après l’arrêt de la base de données,
          RecoverAI a rétabli le service {db.ours.recovered} fois sur {db.ours.faults} et Docker seul {db.base.recovered} fois sur {db.base.faults}.
        </p>
      ) : (
        <p className="muted">H3 non évaluée. Les campagnes ne comportent aucun arrêt de la base de données.</p>
      )}
      <div className="scroll">
        <table>
          <thead><tr><th>Panne</th><th className="num">RecoverAI</th><th className="num">MTTR</th><th className="num">Docker seul</th><th className="num">MTTR</th></tr></thead>
          <tbody>
            {[...labels, "TOTAL"].map((label) => (
              <tr key={label}>
                <td>{label === "TOTAL" ? "Total" : cause(label)}</td>
                <td className="num">{ours[label].recovered} sur {ours[label].faults}</td>
                <td className="num">{time(ours[label].mttr_mean_seconds)}</td>
                <td className="num">{base[label].recovered} sur {base[label].faults}</td>
                <td className="num">{time(base[label].mttr_mean_seconds)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        Mêmes pannes, observées {number(b0.window_seconds / 60, 0)} minutes au plus. Le calcul du MTTR exclut les pannes non rétablies.
      </p>
    </>
  );
}

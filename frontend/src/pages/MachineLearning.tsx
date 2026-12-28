import { useState } from "react";
import { Link } from "react-router-dom";
import { downloadDataset, type DatasetOverview, type ModelStatus } from "../api";
import { Icon } from "../components/Brand";
import { Loading, PageHead, Problem, Section, Status } from "../components/ui";
import { useAction, useApi, useUser } from "../hooks";
import { cause, date, number, score } from "../labels";
import "./machineLearning.css";

function timeLabel(seconds: number) {
  const h = Math.floor(seconds / 3600), m = Math.floor(seconds / 60) % 60, s = seconds % 60;
  return [h && h + " h", m && m + " min", s && s + " s"].filter(Boolean).join(" ") || "0 min";
}

function Model({ model }: { model: ModelStatus }) {
  const info = model.info;
  if (!info) return <Section title="Modèle de diagnostic" aside={<Status value={model.status === "missing" ? ["Absent", "idle"] : ["Illisible", "bad"]} />}>
    <p>Le diagnostic automatique est indisponible. {model.status === "missing"
      ? "Le fichier du modèle configuré est absent."
      : "Vérifiez le modèle et la compatibilité de ses variables avec la version de RecoverAI."}</p>
  </Section>;
  return <section className="section ml-model" aria-label="Modèle de diagnostic">
    <div className="ml-model-head">
      <span className="tile-icon"><Icon name="forest" size={26} /></span>
      <div>
        <div className="row">
          <h2>{info.algorithm === "RandomForestClassifier" ? "Random Forest" : info.algorithm}</h2>
          <Status value={["Modèle chargé", "ok"]} />
        </div>
        <p className="muted small">{info.dataset ? "Jeu d’origine · " + info.dataset : "Jeu d’origine inconnu"}</p>
      </div>
      <dl>
        <div><dt>Arbres</dt><dd>{number(info.trees)}</dd></div>
        <div><dt>Variables</dt><dd>{info.features.length}</dd></div>
        <div><dt>Classes</dt><dd>{info.classes.length}</dd></div>
        <div><dt>Macro-F1 historique</dt><dd>{info.test_macro_f1 === null ? "—" : score(info.test_macro_f1)}</dd></div>
      </dl>
    </div>
    <details>
      <summary>Version, classes et variables</summary>
      <p>Version <b>{model.version}</b> · Graine d’entraînement <b>{info.seed ?? "inconnue"}</b></p>
      {!info.card_compatible && <p className="blocked">La fiche du modèle est absente ou incohérente. Le score historique est masqué.</p>}
      {info.test_macro_f1 !== null && <p className="muted small">Le score provient de la fiche du modèle. Le jeu local ci-dessous n’a pas été évalué sur cette page.</p>}
      <ul className="row">{info.classes.map(c => <li className="env" key={c}>{cause(c)}</li>)}</ul>
      <ul className="ml-features">{info.features.map(f => <li key={f}><code>{f}</code></li>)}</ul>
    </details>
  </section>;
}

function Distribution({ data }: { data: DatasetOverview }) {
  const [windows, setWindows] = useState(false);
  const entries = Object.entries(windows ? data.rows_per_label : data.faults_per_label);
  const max = windows ? Math.max(1, ...entries.map(([, n]) => n)) : data.min_faults_per_class;
  return <Section title="Répartition par classe" aside={
    <div className="switch" role="group" aria-label="Unité du graphique">
      <button aria-pressed={!windows} onClick={() => setWindows(false)}>Pannes</button>
      <button aria-pressed={windows} onClick={() => setWindows(true)}>Fenêtres</button>
    </div>
  }>
    <p className="muted small">{windows
      ? "Une même panne peut produire plusieurs fenêtres. Les périodes normales sont incluses."
      : "Chaque panne compte une seule fois si elle produit au moins une fenêtre exploitable."}</p>
    <ul className="ml-bars">
      {entries.map(([label, count]) => (
        <li key={label}>
          <span>{cause(label)}</span>
          <span className="ml-track" aria-hidden="true">
            <span className={windows ? "windows" : count >= max ? "goal" : ""} style={{ width: Math.min(100, 100 * count / max) + "%" }} />
          </span>
          <span className="num"><b>{number(count)}</b>{!windows && <span className="muted"> / {max}</span>}</span>
        </li>
      ))}
    </ul>
  </Section>;
}

function Progress({ data }: { data: DatasetOverview }) {
  const counts = Object.values(data.faults_per_label);
  const usable = counts.reduce((sum, n) => sum + n, 0);
  const missing = counts.reduce((sum, n) => sum + Math.max(0, data.min_faults_per_class - n), 0);
  const remaining = Math.max(0, data.min_normal_seconds - data.normal_seconds);
  const ready = data.meets_minimums.faults_per_class && data.meets_minimums.normal_hours;
  const excluded = data.excluded_runs;
  const omitted = Object.values(excluded).reduce((sum, n) => sum + n, 0);
  return <Section title="Objectifs de collecte" aside={<Status value={ready ? ["Minimums atteints", "ok"] : ["À compléter", "warn"]} />}>
    <div className="ml-goal">
      <span>Pannes exploitables</span><b>{usable} / {counts.length * data.min_faults_per_class}</b>
      <progress aria-label="Couverture des classes de panne" max={counts.length * data.min_faults_per_class}
        value={counts.length * data.min_faults_per_class - missing} />
      <small>{missing ? missing + " à recueillir pour atteindre " + data.min_faults_per_class + " dans chaque classe." : "Toutes les classes sont couvertes."}</small>
    </div>
    <div className="ml-goal">
      <span>Fonctionnement normal</span><b>{timeLabel(data.normal_seconds)} / {timeLabel(data.min_normal_seconds)}</b>
      <progress aria-label="Durée normale" max={data.min_normal_seconds} value={data.normal_seconds} />
      <small>{remaining ? "Encore " + timeLabel(remaining) + " de fonctionnement normal à observer." : "Durée minimale atteinte."}</small>
    </div>
    {omitted > 0 && <details>
      <summary>Injections exclues ({omitted})</summary>
      <ul className="ml-excluded">
        <li>Mesure de la remédiation <b>{excluded.remediation}</b></li>
        <li>Échec <b>{excluded.failed}</b></li>
        <li>Non terminées <b>{excluded.unfinished}</b></li>
        <li>Sans fenêtre exploitable <b>{excluded.no_window}</b></li>
      </ul>
    </details>}
  </Section>;
}

function SplitPreview({ data }: { data: DatasetOverview }) {
  const { train, validation, test } = data.split_preview;
  const groups = train + validation + test;
  if (!groups) return null;
  const parts = [["Entraînement", train], ["Validation", validation], ["Test", test]] as const;
  return <Section title="Aperçu du découpage" aside={<span className="env">{groups} groupes</span>}>
    <p className="muted small">L’objectif est de réserver 30 % des groupes au test et 70 % à l’entraînement, validation comprise. Les fenêtres d’une panne restent ensemble.</p>
    <div className="ml-split" aria-hidden="true">{parts.map(([name, count]) =>
      <span key={name} style={{ flex: count }} />)}</div>
    <ul className="ml-legend">{parts.map(([name, count]) =>
      <li key={name}>{name} <b>{count}</b> · {number(100 * count / groups)} %</li>)}</ul>
    <p className="muted small">Simulation à partir des données actuelles. Le jeu de test figé reste inchangé.</p>
  </Section>;
}

function Dataset({ data }: { data: DatasetOverview }) {
  const admin = useUser().role === "admin";
  const download = useAction();
  return <>
    <div className="ml-dataset-head">
      <div>
        <div className="row"><h2>Jeu de données local</h2><span className="env">{number(data.rows)} fenêtres</span></div>
        <p className="muted small">Fenêtres de {timeLabel(data.window_seconds)}
          {data.last_window && <> · Dernière fenêtre le <time dateTime={data.last_window}>{date(data.last_window)}</time></>}</p>
      </div>
      {admin && <button className="btn primary row" disabled={!data.rows || download.busy} onClick={() => void download.run(downloadDataset)}>
        <Icon name="download" size={17} />{download.busy ? "Export en cours…" : "Exporter le CSV"}
      </button>}
    </div>
    <Problem error={download.error} />
    {data.message && <p className="ml-note">{data.message}</p>}
    {data.collection_interval_seconds * data.min_samples > data.window_seconds &&
      <p className="ml-note">La cadence actuelle de {data.collection_interval_seconds} s est trop lente pour recueillir {data.min_samples} mesures par fenêtre.
        {admin && <> <Link to="/parametres">Ajuster la collecte</Link></>}</p>}
    <div className="ml-grid">
      <Distribution data={data} />
      <Progress data={data} />
    </div>
    <SplitPreview data={data} />
  </>;
}

export function MachineLearning() {
  const model = useApi<ModelStatus>("/ml/model");
  const dataset = useApi<DatasetOverview>("/ml/dataset");
  const refresh = useAction();
  return <div className="ml-page">
    <PageHead title="Machine Learning">
      <div className="row">
        <button className="icon-btn" aria-label="Actualiser" title="Actualiser" disabled={refresh.busy}
          onClick={() => void refresh.run(() => Promise.all([model.reload(), dataset.reload()]))}><Icon name="refresh" size={17} /></button>
        <Link className="btn row" to="/resultats">Voir les résultats <Icon name="arrow" size={16} /></Link>
      </div>
    </PageHead>
    <Problem error={model.error} />
    {model.data ? <Model model={model.data} /> : !model.error && <Loading />}
    <Problem error={dataset.error} />
    {dataset.data ? <Dataset data={dataset.data} /> : !dataset.error && <Loading />}
  </div>;
}

import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { patch, type Environment } from "../api";
import { Icon, type IconName } from "../components/Brand";
import { Empty, Loading, PageHead, Problem, Section, Status } from "../components/ui";
import { useAction, useApi, useUser } from "../hooks";
import { APP_STATUS, ENVIRONMENT } from "../labels";
import "./settings.css";

const icons: Record<string, IconName> = { development: "terminal", testing: "lab", production: "lock" };

export function Environments() {
  const admin = useUser().role === "admin";
  const { data, error, reload } = useApi<Environment[]>("/environments");
  const [selection, select] = useState<number>();
  const active = data?.find(e => e.id === selection) ?? data?.[0];
  return <>
    <PageHead title="Environnements">
      {admin && <Link className="btn row" to="/audit?action=environment.updated"><Icon name="audit" size={17} />Historique des modifications</Link>}
    </PageHead>
    <p className="lead">{admin
      ? "Sélectionnez un environnement pour gérer ses règles de remédiation et consulter les applications associées."
      : "Consultez les règles appliquées à chaque environnement. Seul un administrateur peut les modifier."}</p>
    <Problem error={error} />
    {!data ? !error && <Loading /> : !active ? <Empty>Aucun environnement disponible.</Empty> : <>
      <div className="environment-grid" role="group" aria-label="Choisir un environnement">
        {data.map(env => <button key={env.id} aria-pressed={active.id === env.id} onClick={() => select(env.id)}>
          <span className={"tile-icon " + (env.is_production ? "purple" : env.name === "testing" ? "amber" : "")}>
            <Icon name={icons[env.name] ?? "server"} size={23} />
          </span>
          <span><b>{ENVIRONMENT[env.name] ?? env.name}</b>
            <small>{env.applications.length} application{env.applications.length > 1 && "s"}</small>
          </span>
          <Status value={env.policy.low_risk === "automatic" ? ["Faible risque automatique", "ok"] : ["Approbation requise", "busy"]} />
        </button>)}
      </div>
      <div className="environment-content">
        <Policy key={active.id} environment={active} admin={admin} reload={reload} />
        <Section title="Applications associées" aside={<span className="env">{active.applications.length}</span>}>
          {!active.applications.length ? <Empty>Aucune application dans cet environnement.</Empty> :
            <ul className="list">{active.applications.map(app => <li className="two" key={app.id}>
              <b>{app.name}</b><Status value={APP_STATUS[app.status]} />
            </li>)}</ul>}
          <Link className="row settings-link" to="/applications">Voir les applications <Icon name="arrow" size={16} /></Link>
        </Section>
      </div>
    </>}
  </>;
}

function Policy({ environment: env, admin, reload }: {
  environment: Environment; admin: boolean; reload: () => Promise<void>;
}) {
  const [description, setDescription] = useState(env.description ?? "");
  const [auto, setAuto] = useState(env.policy.low_risk === "automatic");
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const name = ENVIRONMENT[env.name] ?? env.name;
  const changeAuto = !env.is_production && auto !== env.auto_remediate_low_risk;
  const changeText = description.trim() !== (env.description ?? "");
  const changed = changeAuto || changeText;

  function save(event: FormEvent) {
    event.preventDefault();
    if (!admin || !changed || busy) return;
    if (changeAuto && auto && !window.confirm("Autoriser les réparations à faible risque sans approbation en " + name + " ?")) return;
    setSaved(false);
    void run(async () => {
      const result = await patch<Environment>("/environments/" + env.id, {
        ...(changeText && { description: description.trim() || null }),
        ...(changeAuto && { auto_remediate_low_risk: auto }),
      });
      setDescription(result.description ?? "");
      setAuto(result.auto_remediate_low_risk);
      await reload();
      setSaved(true);
    });
  }

  return <Section title={"Remédiation · " + name}>
    <form className="settings-form" onSubmit={save}>
      {admin ? <label>Description
        <textarea rows={2} maxLength={255} value={description} disabled={busy}
          onChange={e => { setDescription(e.target.value); setSaved(false); }} />
      </label> : <p className="muted">{env.description || "Aucune description."}</p>}
      <div className="setting-row">
        <div><b>Risque faible</b>
          <p>{env.is_production ? "Toute réparation en production exige une approbation." :
            auto ? "Exécution automatique si le conteneur est autorisé." : "Un administrateur doit approuver chaque action."}</p>
        </div>
        {admin && !env.is_production ?
          <input className="policy-switch" type="checkbox" role="switch" aria-label="Remédiation automatique à faible risque"
            checked={auto} disabled={busy} onChange={e => { setAuto(e.target.checked); setSaved(false); }} /> :
          <span className="policy-label"><Icon name={auto ? "check" : "lock"} size={16} />{auto ? "Automatique" : "Approbation"}</span>}
      </div>
      <div className="setting-row">
        <div><b>Risque élevé</b><p>Les actions sensibles nécessitent toujours l’accord d’un administrateur.</p></div>
        <span className="policy-label"><Icon name="lock" size={16} />Approbation</span>
      </div>
      <Problem error={error} />
      {admin && <footer>
        {saved && !changed && <span role="status">Modifications enregistrées.</span>}
        {changed && <button className="btn" type="button" disabled={busy} onClick={() => {
          setDescription(env.description ?? ""); setAuto(env.auto_remediate_low_risk);
        }}>Annuler</button>}
        <button className="btn primary" disabled={busy || !changed}>{busy ? "Enregistrement…" : "Enregistrer"}</button>
      </footer>}
    </form>
  </Section>;
}

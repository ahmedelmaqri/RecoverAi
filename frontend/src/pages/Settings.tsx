import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { patch, type ApiError, type Preferences } from "../api";
import { Icon, ThemeButton } from "../components/Brand";
import { Loading, PageHead, Problem, Section } from "../components/ui";
import { useAction } from "../hooks";
import "./settings.css";

type NumberKey = Exclude<keyof Preferences, "notifications_enabled">;
const fields: [NumberKey, string, string, number, number, string][] = [
  ["collection_interval_seconds", "Intervalle de collecte", "Fréquence des relevés Docker et des contrôles HTTP.", 5, 60, "s"],
  ["cpu_threshold", "Seuil CPU", "Met en évidence une utilisation élevée du processeur dans la vue d’ensemble.", 1, 100, "%"],
  ["memory_threshold", "Seuil RAM", "Signale un dépassement du pourcentage de mémoire allouée au conteneur.", 1, 100, "%"],
  ["remediation_verify_seconds", "Délai de vérification", "Durée maximale du suivi après une réparation, à partir de la prochaine vérification.", 10, 600, "s"],
];

export function Settings({ data, error, reload }: {
  data: Preferences | null; error: ApiError | null; reload: () => Promise<void>;
}) {
  const [draft, setDraft] = useState<Partial<Record<NumberKey, string>>>({});
  const [notify, setNotify] = useState<boolean>();
  const [saved, setSaved] = useState(false);
  const action = useAction();
  if (!data) return error ? <Problem error={error} /> : <Loading />;

  const changes: Partial<Preferences> = {};
  for (const [key] of fields) {
    const value = draft[key];
    if (value !== undefined && Number(value) !== data[key]) changes[key] = Number(value);
  }
  if (notify !== undefined && notify !== data.notifications_enabled) changes.notifications_enabled = notify;
  const changed = !!Object.keys(changes).length;

  function reset() {
    setDraft({});
    setNotify(undefined);
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!changed || action.busy) return;
    setSaved(false);
    void action.run(async () => {
      await patch("/settings", changes);
      await reload();
      reset();
      setSaved(true);
    });
  }

  return <>
    <PageHead title="Paramètres">
      <Link className="btn row" to="/audit?action=settings.updated"><Icon name="audit" size={17} />Historique des modifications</Link>
    </PageHead>
    <p className="lead">Les réglages de supervision et de notification s’appliquent à toute l’équipe.</p>
    <Problem error={error} />
    <form className="settings-form" onSubmit={save}>
      <Section title="Supervision et rétablissement">
        {fields.map(([key, label, help, min, max, unit]) => (
          <div key={key} className="setting-row">
            <div><label htmlFor={key}>{label}</label><p id={key + "-help"}>{help} De {min} à {max} {unit}.</p></div>
            <div className="setting-unit">
              <input type="number" required min={min} max={max} step={1} id={key} aria-describedby={key + "-help"}
                disabled={action.busy} value={draft[key] ?? data[key]}
                onChange={e => { setDraft({ ...draft, [key]: e.target.value }); setSaved(false); }} />
              <span>{unit}</span>
            </div>
          </div>
        ))}
        <p className="settings-hint">Les seuils CPU et RAM sont des repères visuels. Ils ne déclenchent aucune réparation et ne changent pas les scores ML.</p>
      </Section>
      <Section title="Notifications">
        <div className="setting-row">
          <div><label htmlFor="notify">Afficher les notifications d’incident</label>
            <p>Active les bannières et le compteur de la cloche. L’historique et les demandes d’approbation restent accessibles.</p></div>
          <input id="notify" type="checkbox" className="policy-switch" role="switch" checked={notify ?? data.notifications_enabled}
            disabled={action.busy} onChange={e => { setNotify(e.target.checked); setSaved(false); }} />
        </div>
      </Section>
      <Problem error={action.error} />
      <footer>
        {saved && !error && !changed && <span role="status">Paramètres enregistrés.</span>}
        {changed && <button className="btn" type="button" disabled={action.busy} onClick={reset}>Annuler</button>}
        <button className="btn primary" disabled={action.busy || !changed}>{action.busy ? "Enregistrement…" : "Enregistrer"}</button>
      </footer>
    </form>
    <Section title="Apparence">
      <div className="setting-row">
        <div><b>Thème de l’interface</b><p>Le thème choisi s’applique immédiatement dans ce navigateur.</p></div>
        <ThemeButton />
      </div>
    </Section>
  </>;
}

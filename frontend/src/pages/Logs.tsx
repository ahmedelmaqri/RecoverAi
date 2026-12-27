import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { get, type ContainerLogs, type LogLine, type Overview } from "../api";
import { Icon } from "../components/Brand";
import { EmptyPanel, Loading, PageHead, Problem, Status } from "../components/ui";
import { useApi } from "../hooks";
import { time } from "../labels";
import "./logs.css";

const levels: Record<LogLine["level"], string> = {
  info: "Info", warn: "Avertissement", error: "Erreur", debug: "Debug", other: "Autre",
};
const stamp = new Intl.DateTimeFormat("fr-FR", {
  day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
});

export function Logs() {
  const [params, setParams] = useSearchParams();
  const rows = useApi<Overview[]>("/monitoring/overview", 15000);
  const id = params.get("container");
  const selected = id === null ? rows.data?.[0] : rows.data?.find(row => String(row.container_id) === id);
  return <>
    <PageHead title="Logs en direct">
      {!!rows.data?.length && <select aria-label="Conteneur" value={selected?.container_id ?? ""}
        onChange={e => setParams({ container: e.target.value })}>
        {!selected && <option value="" disabled>Choisir un conteneur</option>}
        {rows.data.map(row => <option key={row.container_id} value={row.container_id}>{row.name}</option>)}
      </select>}
    </PageHead>
    <Problem error={rows.error} />
    {!rows.data ? !rows.error && <Loading /> : !selected ?
      <EmptyPanel icon="terminal" title={id ? "Conteneur non disponible" : "Aucun conteneur surveillé"}>
        Vérifiez les autorisations de surveillance dans <Link to="/applications">Applications</Link>.
      </EmptyPanel> : <LogViewer key={selected.container_id} target={selected} />}
  </>;
}

function LogViewer({ target }: { target: Overview }) {
  const [limit, setLimit] = useState(100);
  const [query, setQuery] = useState("");
  const [level, setLevel] = useState("");
  const [paused, setPaused] = useState(false);
  const [data, setData] = useState<ContainerLogs>();
  const [error, setError] = useState<string | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const path = `/monitoring/containers/${target.container_id}/logs?limit=${limit}`;

  // Attendre la réponse précédente. Une réponse tardive ne doit pas modifier une vue en pause.
  useEffect(() => {
    if (paused) return;
    let active = true;
    let timer: number;
    async function poll() {
      try {
        if (!document.hidden) {
          const next = await get<ContainerLogs>(path);
          if (!active) return;
          setData(next);
          setError(null);
        }
      } catch (e) {
        if (active) {
          setError((e as Error).message);
          setData(undefined);
        }
      }
      if (active) timer = window.setTimeout(poll, 3000);
    }
    void poll();
    return () => { active = false; window.clearTimeout(timer); };
  }, [path, paused]);

  const needle = query.trim().toLocaleLowerCase();
  const lines = data?.lines.filter(line => (!level || line.level === level)
    && (!needle || line.message.toLocaleLowerCase().includes(needle))) ?? [];
  useEffect(() => {
    const el = viewport.current;
    if (el && follow.current) el.scrollTop = el.scrollHeight;
  }, [data, level, needle]);

  return <section className="section logs">
    <header className="section-head">
      <span className="log-symbol"><Icon name="terminal" size={21} /></span>
      <div className="log-target"><h2>{target.name}</h2><span>{target.application}</span></div>
      <Status value={error ? ["Indisponible", "bad"] : paused ? ["En pause", "warn"] :
        data ? ["En direct", "ok"] : ["Connexion", "idle"]} />
      <button className="btn" disabled={!data} onClick={() => {
        follow.current = true;
        setPaused(!paused);
      }}><Icon name={paused ? "play" : "pause"} size={16} />{paused ? "Reprendre" : "Pause"}</button>
    </header>
    <div className="log-filters">
      <label><Icon name="search" size={17} />
        <input type="search" placeholder="Rechercher dans les messages" aria-label="Rechercher dans les messages"
          value={query} onChange={e => { follow.current = true; setQuery(e.target.value); }} />
      </label>
      <select aria-label="Niveau" value={level} onChange={e => { follow.current = true; setLevel(e.target.value); }}>
        <option value="">Tous les niveaux</option>
        {Object.entries(levels).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
      <select aria-label="Nombre de lignes" value={limit} disabled={paused} onChange={e => {
        follow.current = true;
        setData(undefined);
        setLimit(Number(e.target.value));
      }}>
        {[50, 100, 200].map(n => <option key={n} value={n}>{n} lignes</option>)}
      </select>
    </div>
    <Problem error={error} />
    {!data ? !error && <Loading /> : <>
      <div className="log-viewport" tabIndex={0} ref={viewport} role="region" aria-label="Lignes du journal"
        onScroll={e => {
          const el = e.currentTarget;
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
        }}>
        {lines.length === 0 ? <div className="log-empty">
          {data.lines.length ? <>Aucun résultat.
            <button className="link" onClick={() => { setLevel(""); setQuery(""); follow.current = true; }}>Effacer les filtres</button>
          </> : "Aucune ligne disponible pour ce conteneur."}
        </div> : <ol>
          {lines.map((line, index) => <li key={index}>
            <time dateTime={line.at ?? undefined}>{line.at ? stamp.format(Date.parse(line.at)) : "—"}</time>
            <span className={`log-level ${line.level}`}>{levels[line.level]}</span>
            <code>{line.message}</code>
          </li>)}
        </ol>}
      </div>
      <footer>
        <span>{lines.length} / {data.lines.length} lignes</span>
        <span>Dernière lecture à {time(data.fetched_at)}{!paused && " · toutes les 3 s"}</span>
      </footer>
    </>}
  </section>;
}

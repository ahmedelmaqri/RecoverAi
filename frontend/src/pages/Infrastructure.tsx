import { useEffect, useRef, useState, type PointerEvent } from "react";
import { Link } from "react-router-dom";
import type { Application, ApplicationDetail, Overview, Page } from "../api";
import { Icon } from "../components/Brand";
import { EmptyPanel, Loading, PageHead, Pager, Problem, Status } from "../components/ui";
import { useAction, useApi, useNow, useUser } from "../hooks";
import { CONTAINER_STATE, ENVIRONMENT, date, number, time } from "../labels";
import { HEIGHT, WIDTH, fresh, layout, topology, type Edge, type Node, type Point } from "../topology";
import { readSelection, saveSelection } from "../mapSelection";
import "./infrastructure.css";

const evidence = {
  traffic: "Trafic déclaré", compose: "Dépendance Compose", up: "Accessible",
  down: "Injoignable", unknown: "État non confirmé",
};
const kinds = { pulse: "Source de trafic", database: "Base de données", server: "Service HTTP", box: "Conteneur" };

export function Infrastructure({ interval = 15 }: { interval?: number }) {
  const userId = useUser().id;
  const [selection, select] = useState(() => readSelection(userId));
  const { offset, appId, nodeId } = selection;
  useEffect(() => saveSelection(userId, selection), [userId, selection]);
  const apps = useApi<Page<Application>>(`/infrastructure/applications?status=VALIDATED&limit=100&offset=${offset}`, 15000);
  const page = apps.data?.offset === offset ? apps.data : null;
  const app = page?.items.find(a => a.id === appId) ?? page?.items[0];
  useEffect(() => {
    if (page && offset && !page.items.length) select({ offset: 0 });
    else if (app && app.id !== appId) select({ offset, appId: app.id });
  }, [page, offset, app, appId]);
  return (
    <>
      <PageHead title="Carte de l’infrastructure">
        {app && <select aria-label="Application" value={app.id} onChange={e => select({ offset, appId: Number(e.target.value) })}>
          {page?.items.map(a => <option value={a.id} key={a.id}>{a.name}</option>)}
        </select>}
      </PageHead>
      <Problem error={apps.error} />
      {app ? <ApplicationMap key={app.id} id={app.id} interval={interval}
        selected={app.id === appId ? nodeId : undefined}
        select={nodeId => select({ offset, appId: app.id, nodeId })} /> : page ?
        <EmptyPanel icon="map" title="Aucune application validée">
          Consultez les <Link to="/applications">applications Docker</Link> pour voir leur état de validation.
        </EmptyPanel> : !apps.error && <Loading />}
      {page && <Pager {...page} onChange={offset => select({ offset })} />}
    </>
  );
}

function ApplicationMap({ id, interval, selected, select }: {
  id: number; interval: number; selected?: string; select: (id: string) => void;
}) {
  const app = useApi<ApplicationDetail>(`/infrastructure/applications/${id}`, 15000);
  const metrics = useApi<Overview[]>("/monitoring/overview", 5000);
  const now = useNow(5000);
  const refresh = useAction();
  const error = app.error ?? metrics.error;
  if (!app.data || !metrics.data) return error ? <Problem error={error} /> : <Loading />;
  const { nodes, edges } = topology(app.data, metrics.data, now, interval);
  const focus = nodes.find(n => n.id === selected) ?? nodes[0];
  if (!focus) return <EmptyPanel icon="box" title="Aucun conteneur disponible">
    Vérifiez la <Link to="/applications">découverte Docker</Link> pour cette application.
  </EmptyPanel>;
  const latest = Math.max(0, ...nodes.map(n => Date.parse(n.row?.latest_sample?.collected_at ?? "") || 0));
  const env = app.data.environment.name;
  return (
    <>
      <Problem error={error} />
      <section className="section map-panel">
        <header className="map-bar">
          <h2>{app.data.name}</h2><span className="env">{ENVIRONMENT[env] ?? env}</span>
          <span className="map-time">{latest ? "Dernière mesure à " + time(latest) : "En attente de mesures"}</span>
          <button className="icon-btn refresh" aria-label="Actualiser la carte" title="Actualiser la carte" disabled={refresh.busy}
            onClick={() => void refresh.run(() => Promise.all([metrics.reload(), app.reload()]))}><Icon name="refresh" size={16} /></button>
        </header>
        <Canvas nodes={nodes} edges={edges} focus={focus} select={select} now={now} interval={interval} />
        <footer className="map-key">
          <Status value={["Opérationnel", "ok"]} /><Status value={["Impacté", "warn"]} />
          <Status value={["Indisponible", "bad"]} /><Status value={["Sans mesure", "idle"]} />
          <span>Les flèches vont du client vers le service.</span>
        </footer>
      </section>
      <Details focus={focus} nodes={nodes} edges={edges} select={select} now={now} interval={interval} />
    </>
  );
}

type GraphProps = {
  nodes: Node[]; edges: Edge[]; focus: Node; select: (id: string) => void; now: number; interval: number;
};
const origin = { x: 0, y: 0 };
const clamp = (v: number) => Math.max(.25, Math.min(v, 2));

function Canvas({ nodes, edges, focus, select, now, interval }: GraphProps) {
  const viewport = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [pan, setPan] = useState(origin);
  const [moved, setMoved] = useState<Record<string, Point>>({});
  const [zoom, setZoom] = useState<number>();
  const drag = useRef<{ id?: string; pointer: number; x: number; y: number; start: Point }>();
  const vertical = width < 680;
  const graph = layout(nodes, edges, vertical);
  const height = Math.min(vertical ? 690 : 560, Math.max(330, graph.height + 80));
  const scale = zoom ?? Math.min(1, (width || graph.width) / graph.width, (height - 60) / graph.height);
  const point = (id: string) => moved[id] ?? graph.positions.get(id)!;
  function reset() {
    setPan(origin);
    setMoved({});
    setZoom(undefined);
  }
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(viewport.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(reset, [vertical]);

  function start(e: PointerEvent<HTMLElement>, id?: string) {
    if (e.button !== 0 || !e.isPrimary) return;
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { pointer: e.pointerId, id, x: e.clientX, y: e.clientY, start: id ? point(id) : pan };
  }
  function move(e: PointerEvent) {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (d.id) setMoved({ ...moved, [d.id]: { x: d.start.x + dx / scale, y: d.start.y + dy / scale } });
    else setPan({ x: d.start.x + dx, y: d.start.y + dy });
  }
  function magnify(factor: number) {
    const next = clamp(scale * factor);
    setZoom(next);
    setPan({ x: pan.x * next / scale, y: pan.y * next / scale });
  }
  return (
    <div className="map-stage" ref={viewport} style={{ height }}>
      <div className="map-viewport" onPointerDown={e => start(e)} onPointerMove={move}
        onLostPointerCapture={() => { drag.current = undefined; }}>
        <div className="map-world" style={{ width: graph.width, height: graph.height,
          transform: `translate(-50%, -50%) translate(${pan.x}px,${pan.y}px) scale(${scale})` }}>
          <svg width={graph.width} height={graph.height} aria-hidden="true">
            {edges.map(edge => <Connection key={edge.from + ":" + edge.to} edge={edge} a={point(edge.from)} b={point(edge.to)} />)}
          </svg>
          {nodes.map(n => {
            const { x, y } = point(n.id);
            const s = n.row?.latest_sample;
            return <button key={n.id} className="map-node" aria-pressed={n.id === focus.id}
              style={{ width: WIDTH, height: HEIGHT, left: x, top: y }}
              onPointerDown={e => start(e, n.id)} onClick={() => select(n.id)} title={n.name}>
              <span className="node-title"><span className={`node-icon ${n.kind}`}><Icon name={n.kind} size={21} /></span>
                <span><small>{kinds[n.kind]}</small><strong>{n.name}</strong></span></span>
              <Status value={n.status} />
              <span className="node-summary">
                {!n.container ? "Trafic déclaré" : s && fresh(s.collected_at, now, interval) ?
                  <><span>CPU <b>{percent(s.cpu_percent)}</b></span><span>RAM <b>{percent(s.memory_percent)}</b></span></>
                  : "Pas de mesure récente"}
              </span>
            </button>;
          })}
        </div>
      </div>
      <span className="map-hint"><Icon name="move" size={15} />Déplacez la carte ou les services</span>
      <div className="map-zoom">
        <button onClick={() => magnify(.8)} disabled={scale <= .25} className="icon-btn" aria-label="Zoom arrière"><Icon name="minus" size={16} /></button>
        <span>{Math.round(scale * 100)} %</span>
        <button onClick={() => magnify(1.25)} disabled={scale >= 2} className="icon-btn" aria-label="Zoom avant"><Icon name="plus" size={16} /></button>
        <button onClick={reset} className="icon-btn" title="Recentrer et réorganiser" aria-label="Recentrer et réorganiser"><Icon name="fit" size={16} /></button>
      </div>
    </div>
  );
}

function Connection({ a, b, edge }: { a: Point; b: Point; edge: Edge }) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const horizontal = Math.abs(dx) / WIDTH > Math.abs(dy) / HEIGHT;
  const x = a.x + WIDTH / 2, y = a.y + HEIGHT / 2;
  const sx = horizontal ? Math.sign(dx) * WIDTH / 2 : 0;
  const sy = horizontal ? 0 : Math.sign(dy) * HEIGHT / 2;
  const midX = x + dx / 2, midY = y + dy / 2;
  const path = horizontal
    ? `M${x + sx} ${y} C${midX} ${y} ${midX} ${y + dy} ${x + dx - sx} ${y + dy}`
    : `M${x} ${y + sy} C${x} ${midY} ${x + dx} ${midY} ${x + dx} ${y + dy - sy}`;
  const angle = horizontal ? dx > 0 ? 0 : 180 : dy > 0 ? 90 : -90;
  return <g className={`map-edge ${edge.evidence}`}>
    <path d={path} />
    <g transform={`translate(${midX} ${midY})`}>
      <circle r="12" /><path d="M-5 0H5M1-4L5 0 1 4" transform={`rotate(${angle})`} />
    </g>
  </g>;
}

const percent = (value: number | null | undefined) => value == null ? "—" : number(value) + " %";

function Details({ focus, nodes, edges, select, now, interval }: GraphProps) {
  const c = focus.container;
  const admin = useUser().role === "admin";
  const sample = focus.row?.latest_sample;
  const s = sample && fresh(sample.collected_at, now, interval) ? sample : null;
  const check = focus.row?.latest_health_check;
  const links = edges.filter(e => e.from === focus.id || e.to === focus.id);
  return (
    <section className="section node-details" aria-label="Détails du service">
      <div className="section-head">
        <span className={`node-icon ${focus.kind}`}><Icon name={focus.kind} /></span>
        <h2>{focus.name}</h2>
        <Status value={focus.status} />
        {focus.row?.open_incident_ids?.map(id => <Link className="map-shortcut" key={id} to={`/incidents/${id}`}>
          <Icon name="incident" size={16} />Incident ouvert n° {id}
        </Link>)}
        {admin && c?.is_monitored && <Link className="map-shortcut" to={`/logs?container=${c.id}`}>
          <Icon name="terminal" size={16} />Voir les logs
        </Link>}
      </div>
      <div className="detail-grid">
        <div>
          <h3>{c ? "Conteneur Docker" : "Source externe"}</h3>
          {c ? <>
            <b>{c.name}</b>
            <p className="muted">{c.image}</p>
            {c.ports.length > 0 && <p className="muted">{c.ports.join(" · ")}</p>}
            <p>État Docker · {s?.state ? CONTAINER_STATE[s.state]?.[0] ?? s.state : "—"}</p>
            <p>Redémarrages · {s?.restart_count ?? "—"}</p>
          </> : <p>Source indiquée par le service destinataire. Aucune mesure ni action Docker sur ce nœud.</p>}
        </div>
        {c && <div>
          <h3>Dernière collecte</h3>
          {sample ? <p>{date(sample.collected_at)}</p> : <p className="muted">Aucune mesure</p>}
          <p>Processeur · <b>{percent(s?.cpu_percent)}</b></p>
          <p>Mémoire · <b>{percent(s?.memory_percent)}</b></p>
          {check && <p>HTTP · {fresh(check.checked_at, now, interval)
            ? <b>{check.status_code ?? "Injoignable"}{check.latency_ms != null && " · " + number(check.latency_ms, 0) + " ms"}</b>
            : "Contrôle ancien"}</p>}
          {check && fresh(check.checked_at, now, interval) && !c.labels["recoverai.healthcheck.url"] &&
            <p className="muted small">Sonde HTTP détectée via Docker</p>}
        </div>}
        <div><h3>Connexions</h3>
          {!links.length && <p className="muted">Aucune liaison identifiée.</p>}
          {links.map(e => {
            const target = e.from === focus.id;
            const other = nodes.find(n => n.id === (target ? e.to : e.from))!;
            return <button className="map-relation" key={e.from + ":" + e.to} onClick={() => select(other.id)}>
              <span>{target ? "Vers" : "Depuis"} <b>{other.name}</b></span>
              <small className={e.evidence}>{evidence[e.evidence]}</small>
            </button>;
          })}
        </div>
      </div>
    </section>
  );
}

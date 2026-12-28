import { useId, useState } from "react";
import type { Metrics, Overview, Sample } from "../api";
import { useApi } from "../hooks";
import { date, number, time } from "../labels";
import { Empty, Loading, Problem } from "./ui";

const ranges = [[15, "15 min"], [60, "1 h"], [360, "6 h"]] as const;

export function Resources({ rows, now, revision }: { rows: Overview[]; now: number; revision: number }) {
  const [selection, select] = useState<number>();
  const [minutes, setMinutes] = useState(15);
  const row = rows.find(r => r.container_id === selection) ?? rows[0];
  if (!row) return null;
  return (
    <section className="section resources">
      <div className="section-head">
        <h2>Utilisation des ressources</h2>
        <select aria-label="Conteneur à afficher" value={row.container_id} onChange={e => select(Number(e.target.value))}>
          {rows.map(r => <option key={r.container_id} value={r.container_id}>{r.name}</option>)}
        </select>
        <div className="switch" role="group" aria-label="Période">
          {ranges.map(([n, label]) => <button key={n} aria-pressed={minutes === n} onClick={() => setMinutes(n)}>{label}</button>)}
        </div>
      </div>
      <History key={[row.container_id, minutes].join("-")} revision={revision} row={row} minutes={minutes} now={now} />
    </section>
  );
}

function History({ row, minutes, now, revision }: { row: Overview; minutes: number; now: number; revision: number }) {
  const { data, error } = useApi<Metrics>(`/monitoring/containers/${row.container_id}/metrics?minutes=${minutes}&limit=5000`, 15000, revision);
  const [cursor, setCursor] = useState<number | null>(null);
  if (!data) return error ? <Problem error={error} /> : <Loading />;
  const end = Math.max(now, Date.parse(data.samples[data.samples.length - 1]?.collected_at ?? "") || 0);
  const span = minutes * 60000;
  const points = data.samples.map(s => ({ ...s, x: 100 * (1 - (end - Date.parse(s.collected_at)) / span) })).filter(s => s.x >= 0);
  const nearest = cursor === null ? undefined : points.reduce((a, b) => Math.abs(a.x - cursor) <= Math.abs(b.x - cursor) ? a : b, points[0]);
  const hovered = nearest && cursor != null && Math.abs(nearest.x - cursor) <= 100 * 60_000 / span ? nearest : undefined;
  const focus = hovered ?? row.latest_sample;
  const graph = { points, end, span, hovered, setCursor };
  return (
    <>
      <Problem error={error} />
      <div className="plots">
        <Plot {...graph} metric="cpu_percent" label="Processeur" value={focus?.cpu_percent} />
        <Plot {...graph} metric="memory_percent" label="Mémoire" value={focus?.memory_percent} />
      </div>
    </>
  );
}

type Point = Sample & { x: number };
type PlotProps = {
  points: Point[]; end: number; span: number; hovered?: Point; setCursor: (x: number | null) => void;
  metric: "cpu_percent" | "memory_percent"; label: string; value?: number | null;
};

function Plot({ points, metric, label, value, end, span, hovered, setCursor }: PlotProps) {
  const id = useId();
  const values = points.flatMap(p => p[metric] ?? []);
  const step = metric === "cpu_percent" ? 25 : 10;
  const max = Math.max(100, Math.ceil(Math.max(...values) / step) * step);
  const min = metric === "memory_percent" && values.length ? Math.max(0, Math.floor(Math.min(...values) / 5) * 5 - 5) : 0;
  const top = min ? Math.min(max, Math.ceil(Math.max(...values) / 5) * 5 + 5) : max;
  const y = (v: number) => 100 * (1 - (v - min) / (top - min));
  // Les interruptions de collecte ne doivent pas apparaître comme des mesures continues.
  const segments: { x: number; y: number }[][] = [];
  let last = -Infinity;
  for (const p of points) {
    const v = p[metric];
    if (v == null) { last = -Infinity; continue; }
    const stamp = Date.parse(p.collected_at);
    if (stamp - last > 60_000) segments.push([]);
    segments[segments.length - 1].push({ x: p.x, y: y(v) });
    last = stamp;
  }
  const marker = hovered ?? points[points.length - 1];
  const ticks = [0, 1, 2, 3, 4];
  return (
    <figure className={metric}>
      <figcaption><span title={metric === "cpu_percent" ? "Docker exprime 100 % par cœur de processeur." : undefined}>{label}</span><strong>{value == null ? "—" : number(value)} {value != null && <small>%</small>}</strong>
        {hovered && <time>{time(hovered.collected_at)}</time>}
      </figcaption>
      {!values.length ? <Empty>Aucune mesure sur cette période.</Empty> :
        <div className="plot" role="img" aria-label={`${label} du ${date(new Date(end - span).toISOString())} au ${date(new Date(end).toISOString())}, minimum ${number(Math.min(...values))} %, maximum ${number(Math.max(...values))} %`}
          onPointerMove={e => {
            const rect = e.currentTarget.getBoundingClientRect();
            setCursor(100 * (e.clientX - rect.left) / rect.width);
          }} onPointerLeave={() => setCursor(null)} onPointerCancel={() => setCursor(null)}>
          {ticks.map(n => <div key={n} className="gridline" style={{ top: n * 25 + "%" }}><span>{number(top - (top - min) * n / 4)} %</span></div>)}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <defs><linearGradient id={id} x2="0" y2="1">
              <stop stopColor="currentColor" stopOpacity=".22" /><stop offset="1" stopColor="currentColor" stopOpacity=".02" />
            </linearGradient></defs>
            {segments.map((segment, i) => {
              const line = segment.map(p => `${p.x},${p.y}`).join(" ");
              return <g key={i}>
                <polygon points={`${segment[0].x},100 ${line} ${segment[segment.length - 1].x},100`} fill={`url(#${id})`} />
                <polyline points={line} vectorEffect="non-scaling-stroke" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" fill="none" />
              </g>;
            })}
          </svg>
          {segments.map((segment, i) => segment.length === 1 && <i key={i} style={{left: segment[0].x+"%", top: segment[0].y+"%"}} />)}
          {hovered && <div className="cursor" style={{left: hovered.x+"%"}} />}
          {marker?.[metric] != null && <i style={{left: marker.x+"%", top: y(marker[metric])+"%"}} />}
          <div className="times">{ticks.map(n => <span key={n}>{time(end - (4 - n) * span / 4).slice(0,5)}</span>)}</div>
        </div>}
    </figure>
  );
}

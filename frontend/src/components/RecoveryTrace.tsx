import { useEffect, useMemo, useRef, useState } from "react";
import type { Container, Metrics } from "../api";
import { duration, number, time } from "../labels";
import type { Phase } from "../trace";

const LEFT = 132;
const RIGHT = 16;
const PLOT = 150;

interface Signal { label: string; unit: string; points: { t: number; v: number | null }[] }

/** La mesure qui raconte la panne : mémoire pour une fuite, processeur pour une saturation, sinon la latence. */
function signalFor(cause: string | null, metrics: Metrics | undefined): Signal {
  const samples = (metrics?.samples ?? []).map((s) => ({ ...s, t: Date.parse(s.collected_at) }));
  if (cause === "cpu_percent" || cause === "CPU_SATURATION")
    return { label: "Processeur", unit: "%", points: samples.map((s) => ({ t: s.t, v: s.cpu_percent })) };
  if (cause === "memory_percent" || cause === "MEMORY_EXHAUSTION")
    return { label: "Mémoire", unit: "%", points: samples.map((s) => ({ t: s.t, v: s.memory_percent })) };
  if (cause === "log_error_count" || cause === "APP_ERROR_5XX")
    return { label: "Erreurs dans les logs", unit: "", points: samples.map((s) => ({ t: s.t, v: s.log_error_count })) };
  return {
    label: "Temps de réponse", unit: "ms",
    points: (metrics?.health_checks ?? []).map((c) => ({ t: Date.parse(c.checked_at), v: c.success ? c.latency_ms : null })),
  };
}

function niceMax(value: number): number {
  const step = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return [1, 2, 5, 10].map((k) => k * step).find((k) => k >= value) ?? value;
}

export function RecoveryTrace({ phases, cause, service, containers, metrics, from, to }: {
  phases: Phase[]; cause: string | null; service: Container | null; containers: Container[];
  metrics: Record<number, Metrics>; from: number; to: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(900);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(200, entry.contentRect.width)));
    if (box.current) observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const signal = useMemo(() => signalFor(cause, service ? metrics[service.id] : undefined), [cause, service, metrics]);
  // Écran étroit : les noms passent au-dessus des bandes au lieu d'être à leur gauche.
  const narrow = width < 620;
  const left = narrow ? 0 : LEFT;
  const lane = narrow ? 34 : 22;
  const above = narrow ? 16 : 0;
  const x = (t: number) => left + ((Math.min(Math.max(t, from), to) - from) / (to - from)) * (width - left - RIGHT);
  const visible = signal.points.filter((p) => p.t >= from && p.t <= to);
  const max = niceMax(Math.max(1, ...visible.map((p) => p.v ?? 0)));
  const y = (v: number) => PLOT - 8 - (v / max) * (PLOT - 34);

  // Ligne coupée là où la mesure manque : une panne ne se dessine pas comme un zéro.
  const lines: string[] = [];
  let segment: string[] = [];
  for (const p of visible) {
    if (p.v === null) {
      if (segment.length) lines.push(segment.join(" "));
      segment = [];
    } else segment.push(`${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`);
  }
  if (segment.length) lines.push(segment.join(" "));

  const failed = (metrics[service?.id ?? -1]?.health_checks ?? [])
    .map((c) => ({ t: Date.parse(c.checked_at), ok: c.success })).filter((c) => !c.ok && c.t >= from && c.t <= to);

  const lanes = containers.map((container) => {
    const samples = (metrics[container.id]?.samples ?? []).map((s) => ({ t: Date.parse(s.collected_at), s }))
      .filter((p) => p.t >= from - 20_000 && p.t <= to);
    return {
      container,
      spans: samples.map((p, i) => ({
        from: Math.max(from, p.t),
        to: Math.min(to, samples[i + 1]?.t ?? p.t + 15_000, p.t + 45_000),
        tone: p.s.state !== "running" ? "bad" : p.s.health === "unhealthy" ? "warn" : p.s.health === "starting" ? "busy" : "ok",
      })).filter((s) => s.to > s.from),
    };
  });

  const phaseTop = PLOT + 10 + lanes.length * lane + 8 + above;
  const height = phaseTop + 14 + 24;
  const tickStep = [10, 15, 30, 60, 120, 300, 600, 1800, 3600, 21600, 86400].find(
    (s) => (to - from) / 1000 / s <= Math.max(3, (width - left) / 110)) ?? 86400;
  const ticks: number[] = [];
  for (let t = Math.ceil(from / (tickStep * 1000)) * tickStep * 1000; t <= to; t += tickStep * 1000) ticks.push(t);

  const nearest = hover === null || !visible.length ? null
    : visible.reduce((a, b) => (Math.abs(b.t - hover) < Math.abs(a.t - hover) ? b : a));
  const start = phases[0]?.from ?? from;

  return (
    <div className="trace" ref={box}>
      <svg
        width={width} height={height} role="img"
        aria-label={`${signal.label} et état des conteneurs. ${phases.map((p) => `${p.label} : ${duration((p.to - p.from) / 1000)}`).join(", ")}.`}
        onMouseMove={(e) => {
          const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
          setHover(px < left ? null : from + ((px - left) / (width - left - RIGHT)) * (to - from));
        }}
        onMouseLeave={() => setHover(null)}
      >
        <text x={0} y={12} className="trace-label">{signal.label}{signal.unit && ` (${signal.unit})`}</text>
        {[0, max].map((v) => (
          <g key={v}>
            <line x1={left} x2={width - RIGHT} y1={y(v)} y2={y(v)} className="trace-grid" />
            <text x={narrow ? 0 : left - 8} y={y(v) + (narrow ? -3 : 4)} textAnchor={narrow ? "start" : "end"} className="trace-tick">{number(v, 0)}</text>
          </g>
        ))}
        {phases.map((p) => (
          <line key={p.key + p.from} x1={x(p.from)} x2={x(p.from)} y1={22} y2={phaseTop + 14} className={`trace-cut ${p.key}`} />
        ))}
        {failed.map((c) => <rect key={c.t} x={x(c.t) - 1.5} y={y(0) - 12} width={3} height={12} className="trace-fail" />)}
        {lines.map((points, i) => points.includes(" ")
          ? <polyline key={i} points={points} className="trace-line" />
          : <circle key={i} cx={points.split(",")[0]} cy={points.split(",")[1]} r={2} className="trace-dot" />)}
        {nearest && (
          <g>
            <line x1={x(nearest.t)} x2={x(nearest.t)} y1={22} y2={phaseTop} className="trace-cursor" />
            {nearest.v !== null && <circle cx={x(nearest.t)} cy={y(nearest.v)} r={3.5} className="trace-dot" />}
          </g>
        )}
        {lanes.map(({ container, spans }, i) => {
          const top = PLOT + 10 + i * lane + above;
          return (
            <g key={container.id}>
              <text x={0} y={top + (narrow ? -3 : 11)} className="trace-label">{container.service_name ?? container.name}</text>
              {spans.map((s) => (
                <rect key={s.from} x={x(s.from)} y={top + 2} width={Math.max(1, x(s.to) - x(s.from) + 0.5)} height={10} className={`lane ${s.tone}`}>
                  <title>{container.service_name ?? container.name}</title>
                </rect>
              ))}
            </g>
          );
        })}
        <text x={0} y={phaseTop + (narrow ? -4 : 11)} className="trace-label">Étapes</text>
        {phases.map((p) => (
          <rect key={p.key + p.from} x={x(p.from)} y={phaseTop} width={Math.max(2, x(p.to) - x(p.from))} height={14}
            className={`phase ${p.key}${p.running ? " running" : ""}`}>
            <title>{p.label}</title>
          </rect>
        ))}
        {ticks.filter((t) => x(t) > left + 14 && x(t) < width - 26).map((t) => <text key={t} x={x(t)} y={height - 4} textAnchor="middle" className="trace-tick">{time(t).slice(0, tickStep < 60 ? 8 : 5)}</text>)}
      </svg>
      <p className="trace-read" aria-hidden="true">
        {nearest
          ? `${time(nearest.t)} : ${nearest.v === null ? "aucune réponse" : `${number(nearest.v)} ${signal.unit}`}`
          : failed.length ? "Traits rouges : contrôles de santé en échec." : " "}
      </p>
      <ol className="phases">
        {phases.map((p) => (
          <li key={p.key + p.from} className={p.key}>
            <span>{p.label}</span>
            <strong>{duration((p.to - p.from) / 1000)}{p.running && "…"}</strong>
          </li>
        ))}
        {phases.length > 0 && (
          <li className="total">
            <span>{phases[0].key === "detect" ? "Depuis la panne" : "Depuis l'alerte"}</span>
            <strong>{duration((phases[phases.length - 1].to - start) / 1000)}</strong>
          </li>
        )}
      </ol>
    </div>
  );
}

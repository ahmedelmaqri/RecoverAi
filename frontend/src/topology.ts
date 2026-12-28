import type { ApplicationDetail, Container, Overview } from "./api";
import { CONTAINER_STATE, type Tone } from "./labels";

export type Point = { x: number; y: number };
export type Node = {
  id: string;
  name: string;
  kind: "server" | "database" | "box" | "pulse";
  status: [string, Tone];
  container?: Container;
  row?: Overview;
};
export type Edge = {
  from: string;
  to: string;
  evidence: "traffic" | "compose" | "up" | "down" | "unknown";
};

export const freshnessMs = (intervalSeconds = 15) => Math.max(60_000, 2_000 * intervalSeconds);
export const fresh = (stamp: string, now: number, intervalSeconds = 15) =>
  Math.abs(now - Date.parse(stamp)) <= freshnessMs(intervalSeconds);

function health(row: Overview | undefined, now: number, interval: number): Node["status"] {
  const s = row?.latest_sample;
  const check = row?.latest_health_check;
  if (!s) return ["En attente", "idle"];
  if (!fresh(s.collected_at, now, interval)) return ["Mesure ancienne", "idle"];
  if (s.status === "error" || !s.state) return ["Sans mesure", "idle"];
  if (s.state !== "running") return CONTAINER_STATE[s.state] ?? ["État inconnu", "idle"];
  if (check && fresh(check.checked_at, now, interval)) {
    if (Object.values(check.dependencies ?? {}).some(v => v === "down")) return ["Impacté", "warn"];
    if (!check.success) return ["Indisponible", "bad"];
  }
  if (s.health === "unhealthy") return ["Indisponible", "bad"];
  if (check && !fresh(check.checked_at, now, interval)) return ["Contrôle ancien", "idle"];
  if (s.status !== "ok" || s.health === "starting") return ["À vérifier", "idle"];
  return ["Opérationnel", "ok"];
}

function kind(c: Container, row?: Overview): Node["kind"] {
  if (/(^|\/)(postgres|mysql|mariadb|mongo|redis|cockroachdb)(:|@|$)/i.test(c.image)) return "database";
  return c.labels["recoverai.healthcheck.url"] || row?.latest_health_check ? "server" : "box";
}

/** Une application à la fois. Les relations Compose décrivent la configuration,
 * seuls les contrôles récents peuvent attester une panne de dépendance. */
export function topology(app: ApplicationDetail, rows: Overview[], now: number, interval = 15) {
  const nodes: Node[] = [];
  const edges: Edge[] = [];
  if (app.status !== "VALIDATED") return { nodes, edges };
  const containers = app.containers.filter(c => c.state !== "removed");
  const metrics = new Map(rows.filter(r => r.application_id === app.id).map(r => [r.container_id, r]));
  const services = new Map<string, Container[]>();
  for (const c of containers) {
    const name = c.service_name || c.name;
    if (!services.has(name)) services.set(name, []);
    services.get(name)!.push(c);
  }
  const sources = new Set<string>();
  for (const c of containers) {
    const id = String(c.id);
    const row = c.is_monitored ? metrics.get(c.id) : undefined;
    const service = c.service_name || c.name;
    const name = services.get(service)!.length > 1 ? c.name : service;
    nodes.push({ id, name, kind: kind(c, row), container: c, row,
      status: c.is_monitored ? health(row, now, interval) : ["Non surveillé", "idle"] });

    const source = c.labels["recoverai.traffic-source"]?.trim();
    if (source && services.has(source)) {
      for (const other of services.get(source)!) {
        if (other.id !== c.id) edges.push({ from: String(other.id), to: id, evidence: "traffic" });
      }
    } else if (source) {
      const from = "source:" + source;
      if (!sources.has(from)) {
        nodes.push({ id: from, name: source, kind: "pulse", status: ["Non surveillé", "idle"] });
        sources.add(from);
      }
      edges.push({ from, to: id, evidence: "traffic" });
    }

    const check = row?.latest_health_check;
    const deps = new Map(Object.entries(check?.dependencies ?? {}));
    const declared = (c.labels["com.docker.compose.depends_on"] ?? "")
      .split(",").map(d => d.split(":")[0].trim()).filter(Boolean);
    for (const dep of new Set([...declared, ...deps.keys()])) {
      const targets = services.get(dep) ?? containers.filter(other => other.name === dep);
      const value = deps.get(dep);
      // Le contrôle d'un service répliqué ne désigne pas une réplique précise.
      const observed = check && fresh(check.checked_at, now, interval) && targets.length === 1;
      for (const target of targets) {
        if (target.id === c.id) continue;
        const evidence = observed && (value === "up" || value === "down") ? value
          : declared.includes(dep) ? "compose" : "unknown";
        edges.push({ from: id, to: String(target.id), evidence });
      }
    }
  }
  // Plusieurs noms peuvent désigner la même connexion. Privilégier le contrôle.
  const rank = { traffic: 0, unknown: 1, compose: 2, up: 3, down: 4 };
  const connections = new Map<string, Edge>();
  for (const edge of edges) {
    const key = edge.from + ":" + edge.to;
    const previous = connections.get(key);
    if (!previous || rank[edge.evidence] > rank[previous.evidence]) connections.set(key, edge);
  }
  return { nodes, edges: [...connections.values()] };
}

export const WIDTH = 214;
export const HEIGHT = 142;

// Rangées de dépendances, avec repli dans la dernière rangée pour les cycles.
export function layout(nodes: Node[], edges: Edge[], vertical: boolean) {
  const remaining = new Set(nodes.map(n => n.id));
  const layers: string[][] = [];
  while (remaining.size) {
    const children = new Set(edges.filter(e => remaining.has(e.from)).map(e => e.to));
    const roots = [...remaining].filter(id => !children.has(id));
    const layer = roots.length ? roots : [...remaining];
    layers.push(layer);
    layer.forEach(id => remaining.delete(id));
  }
  const positions = new Map<string, Point>();
  const count = Math.max(1, ...layers.map(layer => layer.length));
  const width = vertical ? count * (WIDTH + 26) : layers.length * (WIDTH + 94) - 54;
  const height = vertical ? layers.length * (HEIGHT + 64) - 30 : count * (HEIGHT + 34);
  layers.forEach((layer, i) => layer.forEach((id, j) => {
    const slot = j + (count - layer.length) / 2;
    positions.set(id, vertical
      ? { x: 13 + slot * (WIDTH + 26), y: 17 + i * (HEIGHT + 64) }
      : { x: 20 + i * (WIDTH + 94), y: 17 + slot * (HEIGHT + 34) });
  }));
  return { positions, width, height };
}

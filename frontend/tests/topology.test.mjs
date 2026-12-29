import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

// Utiliser la même résolution TypeScript que le client, y compris sous Node 20.
const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
const { topology, layout } = await vite.ssrLoadModule("/src/topology.ts");
const { readSelection, saveSelection } = await vite.ssrLoadModule("/src/mapSelection.ts");
await vite.close();

const now = Date.parse("2026-01-01T12:00:00Z");
const stamp = new Date(now).toISOString();
function lab() {
  const api = {
    id: 1, is_monitored: true, name: "lab-api-1", service_name: "api", image: "lab-api",
    labels: {
      "recoverai.traffic-source": "load",
      "recoverai.healthcheck.url": "http://api/health",
      "com.docker.compose.depends_on": "db:service_healthy:false",
    },
  };
  const db = { id: 2, is_monitored: true, name: "lab-db-1", service_name: "db", image: "postgres:16", labels: {} };
  const app = { id: 9, status: "VALIDATED", containers: [api, db] };
  const rows = app.containers.map(c => ({
    application_id: app.id, container_id: c.id,
    latest_sample: { collected_at: stamp, status: "ok", state: "running" },
  }));
  rows[0].latest_health_check = { checked_at: stamp, success: true, dependencies: { db: "up" } };
  return { app, rows };
}

test("relie le trafic déclaré et les services sans dupliquer les liens Compose", () => {
  const { app, rows } = lab();
  const { nodes, edges } = topology(app, rows, now);
  assert.deepEqual(edges, [
    { from: "source:load", to: "1", evidence: "traffic" },
    { from: "1", to: "2", evidence: "up" },
  ]);
  assert.equal(nodes.find(n => n.name === "load").status[1], "idle");
  assert.equal(nodes.find(n => n.name === "db").kind, "database");
  for (const vertical of [true, false]) {
    const { positions } = layout(nodes, edges, vertical);
    const axis = vertical ? "y" : "x";
    for (const e of edges) assert.ok(positions.get(e.from)[axis] < positions.get(e.to)[axis]);
  }
});

test("distingue une panne locale, son impact vérifié et la reprise", () => {
  const { app, rows } = lab();
  const tones = () => topology(app, rows, now).nodes.filter(n => n.container).map(n => n.status[1]);
  rows[1].latest_sample.state = "exited";
  rows[0].latest_health_check = null;
  assert.deepEqual(tones(), ["ok", "bad"]);
  rows[0].latest_health_check = { checked_at: stamp, success: false, dependencies: {} };
  assert.deepEqual(tones(), ["bad", "bad"]);
  rows[0].latest_health_check.dependencies.db = "down";
  assert.deepEqual(tones(), ["warn", "bad"]);
  assert.equal(topology(app, rows, now).edges[1].evidence, "down");
  rows[1].latest_sample.state = "running";
  rows[0].latest_health_check = lab().rows[0].latest_health_check;
  assert.deepEqual(tones(), ["ok", "ok"]);
});

test("ignore les mesures anciennes, absentes ou hors du périmètre validé", () => {
  const { app, rows } = lab();
  const old = topology(app, rows, now + 61_000);
  assert.ok(old.nodes.every(n => n.status[1] === "idle"));
  assert.equal(old.edges[1].evidence, "compose");
  rows[0].application_id = 10;
  app.containers[1].is_monitored = false;
  assert.ok(topology(app, rows, now).nodes.every(n => !n.row));
  app.containers[1].state = "removed";
  assert.ok(!topology(app, [], now).nodes.some(n => n.name === "db"));
  app.status = "PENDING";
  assert.deepEqual(topology(app, rows, now), { nodes: [], edges: [] });
});

test("ne déduit pas l'état individuel des répliques du contrôle global", () => {
  const { app, rows } = lab();
  app.containers.push({ ...app.containers[1], id: 3, name: "lab-db-2" });
  const { edges } = topology(app, rows, now);
  assert.deepEqual(edges.filter(e => e.from === "1").map(e => e.evidence), ["compose", "compose"]);
});

test("place aussi les services isolés et les cycles", () => {
  const nodes = ["a", "b", "c"].map(id => ({ id }));
  const { positions } = layout(nodes, [{ from: "a", to: "b" }, { from: "b", to: "a" }], false);
  assert.equal(positions.size, 3);
  assert.notDeepEqual(positions.get("a"), positions.get("b"));
});

test("la carte conserve les mesures récentes quand la collecte passe à une minute", () => {
  const { app, rows } = lab();
  const current = topology(app, rows, now + 61_000, 60);
  assert.deepEqual(current.nodes.map(n => n.status), topology(app, rows, now).nodes.map(n => n.status));
  assert.ok(topology(app, rows, now + 121_000, 60).nodes.every(n => n.status[1] === "idle"));
});

test("identifie le serveur par le contrôle HTTP découvert sans label", () => {
  const { app, rows } = lab();
  delete app.containers[0].labels["recoverai.healthcheck.url"];
  assert.equal(topology(app, rows, now).nodes.find(n => n.id === "1").kind, "server");
});

test("restaure la page, l’application et le nœud du compte après rechargement", t => {
  const entries = new Map();
  const original = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  t.after(() => {
    if (original) Object.defineProperty(globalThis, "localStorage", original);
    else delete globalThis.localStorage;
  });
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
    getItem: key => entries.get(key) ?? null,
    setItem: (key, value) => entries.set(key, value),
  } });
  const choice = { offset: 100, appId: 120, nodeId: "api" };
  saveSelection(1, choice);
  assert.deepEqual(readSelection(1), choice);
  assert.deepEqual(readSelection(2), { offset: 0 });
  saveSelection(1, { offset: 0, appId: 3 });
  assert.deepEqual(readSelection(1), { offset: 0, appId: 3 });
  entries.set([...entries.keys()][0], "invalid");
  assert.deepEqual(readSelection(1), { offset: 0 });
});

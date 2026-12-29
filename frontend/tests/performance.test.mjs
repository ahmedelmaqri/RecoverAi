import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { transformWithEsbuild } from "vite";

const file = new URL("../src/trace.ts", import.meta.url);
const { code } = await transformWithEsbuild(await readFile(file, "utf8"), file.pathname, { format: "esm" });
const { performanceAlert, phases } = await import("data:text/javascript," + encodeURIComponent(code));

const at = seconds => new Date(1_700_000_000_000 + 1000 * seconds).toISOString();
const incident = {
  detected_at: at(0), resolved_at: at(120),
  alerts: [{ detector: "zscore", code: "cpu_percent", container_id: 9 }],
  events: [{ to_status: "RESOLVED", user_name: null }],
};

test("le suivi automatique est distinct de l'examen manuel", () => {
  const diagnosis = { created_at: at(30) };
  assert.equal(performanceAlert(incident).container_id, 9);
  const result = phases(incident, diagnosis, null, null, Date.parse(at(180)));
  assert.deepEqual(result.map(p => p.label), ["Suivi des mesures"]);
  assert.equal(result[0].running, false);
  const manual = { ...incident, events: [{ to_status: "INVESTIGATING", user_name: "Admin" }] };
  assert.equal(phases(manual, diagnosis, null, null, Date.parse(at(180))).at(-1).key, "human");
});

test("la vérification continue après une réparation si les mesures restent à contrôler", () => {
  const mixed = { ...incident, alerts: [...incident.alerts, { detector: "rule", code: "HTTP_ERROR" }] };
  assert.equal(performanceAlert(mixed), null);
  const action = { requested_at: at(15), approved_at: at(25), executed_at: at(35), finished_at: at(45),
    approval_id: 1, status: "SERVICE_RECOVERED", logs: [{ kind: "monitor_metrics" }] };
  const result = phases(mixed, null, action, null, Date.parse(at(180)));
  assert.equal(result.at(-1).label, "Suivi des mesures");
  assert.equal(result.at(-1).from, Date.parse(at(45)));
  assert.equal(result.at(-1).to, Date.parse(at(120)));
});

test("la stabilité est contrôlée après une vérification en échec", () => {
  const action = { status: "RECOVERY_FAILED", requested_at: at(10), approval_id: null,
    approved_at: at(11), executed_at: at(12), finished_at: at(45), logs: [] };
  const result = phases(incident, null, action, null, Date.parse(at(180)));
  assert.equal(result.at(-1).label, "Contrôle de stabilité");
  assert.equal(result.at(-1).from, Date.parse(at(45)));
  assert.equal(result.at(-1).to, Date.parse(at(120)));
});

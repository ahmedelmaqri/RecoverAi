import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { transformWithEsbuild } from "vite";

const file = new URL("../src/labels.ts", import.meta.url);
const { code } = await transformWithEsbuild(await readFile(file, "utf8"), file.pathname, { format: "esm" });
const { featureName, featureValue } = await import("data:text/javascript," + encodeURIComponent(code));

test("les taux sont des fractions mais les mesures CPU et mémoire sont déjà des pourcentages", () => {
  assert.equal(featureValue("db_running_ratio", 0.5714), "57,14 %");
  assert.equal(featureValue("api_cpu_max", 187.15), "187,15 %");
  assert.equal(featureValue("db_mem_pct_mean", 48), "48 %");
  assert.equal(featureValue("hc_latency_mean", 27.5), "27,5 ms");
  assert.equal(featureValue("z_hc_latency", -4), "-4");
  assert.equal(featureValue("api_mem_slope_pct_per_min", -0.5), "-0,5 pt/min");
});

test("une mesure absente se distingue de zéro et d’un indicateur faux", () => {
  assert.equal(featureValue("api_log_error", 0), "0");
  assert.equal(featureValue("api_oom_killed", 0), "Non");
  assert.equal(featureValue("api_oom_killed", 1), "Oui");
  assert.equal(featureValue("db_exit_nonzero", null), "Non mesuré");
  assert.equal(featureName("api_log_exception"), "Exceptions dans les logs");
  assert.equal(featureName("future_variable"), "future_variable");
});

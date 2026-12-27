import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { transformWithEsbuild } from "vite";

// Compiler le module TypeScript sans ouvrir un serveur Vite pendant les autres tests.
const file = new URL("../src/userManagement.ts", import.meta.url);
const { code } = await transformWithEsbuild(await readFile(file, "utf8"), file.pathname, { format: "esm" });
const { accountPermissions, accountRequest, usersPath, lastOffset } = await import("data:text/javascript," + encodeURIComponent(code));

const account = { id: 3, role: "admin", is_active: true };

function form(values) {
  const data = new FormData();
  for (const [key, value] of Object.entries(values)) data.set(key, value);
  return data;
}

test("protège son propre compte et le dernier administrateur actif", () => {
  assert.deepEqual(accountPermissions(account, 3, 1), { self: true, canChangeRole: false, canRemove: false });
  assert.deepEqual(accountPermissions(account, 3, 2), { self: true, canChangeRole: true, canRemove: false });
  assert.equal(accountPermissions(account, 4, 1).canRemove, false);
  assert.equal(accountPermissions({ ...account, is_active: false }, 4, 1).canRemove, true);
  assert.equal(accountPermissions({ ...account, role: "operator" }, 4, 1).canRemove, true);
});

test("la recherche encode les caractères spéciaux et conserve le filtre désactivé", () => {
  const url = new URL(usersPath("  user+test@demo.fr  ", "operator", "false", 10, 10), "http://localhost");
  assert.deepEqual(Object.fromEntries(url.searchParams), {
    q: "user+test@demo.fr", role: "operator", is_active: "false", limit: "10", offset: "10",
  });
  assert.equal(usersPath(" ", "", "", 0, 10), "/users?offset=0&limit=10");
  assert.equal(lastOffset({ total: 11, limit: 10 }), 10);
  assert.equal(lastOffset({ total: 10, limit: 10 }), 0);
  assert.equal(lastOffset({ total: 0, limit: 10 }), 0);
});

test("la création valide la confirmation et ne la transmet jamais", () => {
  const password = "abc123456789";
  const values = { email: " name@example.org ", full_name: " ", role: "operator", status: "inactive", password };
  const create = { kind: "create" };
  assert.throws(() => accountRequest(create, form({ ...values, password: "court" })), /12 et 128/);
  assert.throws(() => accountRequest(create, form({ ...values, confirmation: "différent" })), /correspondent/);
  assert.deepEqual(accountRequest(create, form({ ...values, confirmation: password })), {
    method: "POST", path: "/users",
    body: { email: "name@example.org", full_name: null, role: "operator", is_active: false, password },
  });
});

test("chaque modification envoie uniquement les champs concernés", () => {
  const password = "mot de passe de test";
  const data = form({ full_name: " Ada ", email: "blocked@example.org", role: "operator", password, confirmation: password });
  const make = kind => accountRequest({ kind, account }, data);
  assert.deepEqual(make("edit"), { method: "PATCH", path: "/users/3", body: { full_name: "Ada" } });
  assert.deepEqual(make("role").body, { role: "operator" });
  assert.deepEqual(make("password").body, { password });
  assert.deepEqual(make("toggle").body, { is_active: false });
  assert.deepEqual(accountRequest({ kind: "toggle", account: { ...account, is_active: false } }, data).body, { is_active: true });
  assert.deepEqual(make("delete"), { method: "DELETE", path: "/users/3" });
});

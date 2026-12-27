import type { Account, UserPage } from "./api";

export type AccountAction =
  | { kind: "create"; account?: undefined }
  | { kind: "edit" | "role" | "password" | "toggle" | "delete"; account: Account };

export const roles = { admin: "Administrateur", operator: "Opérateur" };

export function accountPermissions(account: Account, currentId: number, activeAdmins: number) {
  const self = account.id === currentId;
  const lastAdmin = account.role === "admin" && account.is_active && activeAdmins <= 1;
  return { self, canChangeRole: !lastAdmin, canRemove: !self && !lastAdmin };
}

export function usersPath(q: string, role: string, active: string, offset: number, limit: number) {
  const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (q.trim()) params.set("q", q.trim());
  if (role) params.set("role", role);
  if (active) params.set("is_active", active);
  return "/users?" + params;
}

export function lastOffset(page: UserPage) {
  return Math.floor(Math.max(0, page.total - 1) / page.limit) * page.limit;
}

// Chaque formulaire transmet uniquement les champs de l'action demandée.
export function accountRequest(action: AccountAction, form: FormData) {
  const field = (key: string) => String(form.get(key) ?? "");
  const password = () => {
    const value = field("password");
    if (Array.from(value).length < 12 || Array.from(value).length > 128)
      throw new Error("Le mot de passe doit contenir entre 12 et 128 caractères.");
    if (value !== field("confirmation")) throw new Error("Les mots de passe ne correspondent pas.");
    return value;
  };
  const name = field("full_name").trim() || null;
  const role = field("role");
  if (action.kind === "create") {
    return { method: "POST", path: "/users", body: {
      email: field("email").trim(), full_name: name, role, is_active: field("status") === "active", password: password(),
    }};
  }
  const path = "/users/" + action.account.id;
  switch (action.kind) {
    case "edit": return { method: "PATCH", path, body: { full_name: name } };
    case "role": return { method: "PATCH", path, body: { role } };
    case "password": return { method: "PATCH", path, body: { password: password() } };
    case "toggle": return { method: "PATCH", path, body: { is_active: !action.account.is_active } };
    case "delete": return { method: "DELETE", path };
  }
}

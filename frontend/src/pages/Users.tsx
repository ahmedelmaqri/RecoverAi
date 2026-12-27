import { useEffect, useRef, useState } from "react";
import type { Account, User, UserPage } from "../api";
import { Icon, type IconName } from "../components/Brand";
import { Loading, PageHead, Problem, Status } from "../components/ui";
import { useApi, useUser } from "../hooks";
import { accountPermissions, lastOffset, roles, usersPath, type AccountAction } from "../userManagement";
import { AccountDialog } from "./AccountDialog";
import "./users.css";

const limit = 10;
const day = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", year: "numeric" });

function UserStats({ counts }: { counts?: UserPage["counts"] }) {
  const cards: [IconName, string, number | undefined, string][] = [
    ["users", "Utilisateurs", counts?.total, ""],
    ["check", "Actifs", counts?.active, "green"],
    ["pause", "Désactivés", counts && counts.total - counts.active, "amber"],
    ["approval", "Admins actifs", counts?.active_admins, "purple"],
  ];
  return <div className="statistics">{cards.map(([icon, label, count, color]) => (
    <div key={label}>
      <span className={"tile-icon " + color}><Icon name={icon} size={23} /></span>
      <div>{label}<strong>{count ?? "—"}</strong></div>
    </div>
  ))}</div>;
}

function AccountMenu({ account, activeAdmins, open }: {
  account: Account; activeAdmins: number; open: (action: AccountAction) => void;
}) {
  const { self, canChangeRole, canRemove } = accountPermissions(account, useUser().id, activeAdmins);
  const trigger = useRef<HTMLButtonElement>(null);
  const [position, setPosition] = useState<"above" | "below" | null>(null);
  useEffect(() => {
    if (!position) return;
    function dismiss(e: PointerEvent) {
      if (!trigger.current?.parentElement?.contains(e.target as Node)) setPosition(null);
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [position]);

  function item(kind: Exclude<AccountAction["kind"], "create">, icon: IconName, label: string, disabled = false) {
    return <button disabled={disabled} className={kind === "delete" ? "remove" : ""}
      onClick={() => { trigger.current?.focus(); setPosition(null); open({ kind, account }); }}>
      <Icon name={icon} size={17} />{label}
    </button>;
  }

  return <div className="account-menu"
    onBlur={e => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setPosition(null); }}
    onKeyDown={e => { if (e.key === "Escape") { setPosition(null); trigger.current?.focus(); } }}>
    <button ref={trigger} className="icon-btn" aria-expanded={!!position} aria-label={"Actions pour " + account.email}
      onClick={e => {
        const { top, bottom } = e.currentTarget.getBoundingClientRect();
        setPosition(position ? null : window.innerHeight - bottom < 300 && top > window.innerHeight - bottom ? "above" : "below");
      }}><Icon name="more" /></button>
    {position && <div className={"account-options " + position}>
      {item("edit", "edit", "Modifier le profil")}
      {item("role", "approval", "Changer le rôle", !canChangeRole)}
      {item("password", "lock", "Réinitialiser le mot de passe")}
      {account.is_active ? item("toggle", "pause", "Désactiver", !canRemove) : item("toggle", "play", "Réactiver")}
      {item("delete", "trash", "Supprimer", !canRemove)}
      {self && <small>{!canChangeRole && "Vous êtes le dernier admin actif. "}Vous ne pouvez ni désactiver ni supprimer votre compte.</small>}
    </div>}
  </div>;
}

export function Users({ onUserChange }: { onUserChange: (user: User) => void }) {
  const current = useUser();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [role, setRole] = useState("");
  const [active, setActive] = useState("");
  const [offset, setOffset] = useState(0);
  const [action, setAction] = useState<AccountAction | null>(null);
  const [message, setMessage] = useState("");
  const { data, error, reload } = useApi<UserPage>(usersPath(query, role, active, offset, limit));

  useEffect(() => {
    if (search.trim() === query) return;
    const timer = setTimeout(() => { setQuery(search.trim()); setOffset(0); }, 250);
    return () => clearTimeout(timer);
  }, [search, query]);
  useEffect(() => {
    if (data && data.offset > lastOffset(data)) setOffset(lastOffset(data));
  }, [data]);
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 5500);
    return () => clearTimeout(timer);
  }, [message]);

  function reset() {
    setSearch(""); setQuery(""); setRole(""); setActive(""); setOffset(0);
  }
  function saved(notice: string, updated: Account | null) {
    setMessage(notice);
    setAction(null);
    if (updated?.id === current.id) {
      onUserChange(updated);
      if (updated.role !== "admin") return;
    }
    void reload();
  }

  return <>
    <PageHead title="Gestion des utilisateurs">
      <button className="btn primary row" onClick={() => setAction({ kind: "create" })}>
        <Icon name="plus" />Ajouter un utilisateur
      </button>
    </PageHead>
    <UserStats counts={data?.counts} />
    {message && <div role="status" className="account-success row">
      <Icon name="check" /><span>{message}</span>
      <button className="icon-btn" aria-label="Masquer la confirmation" onClick={() => setMessage("")}><Icon name="close" /></button>
    </div>}
    <section className="section user-list" aria-label="Liste des utilisateurs">
      <div className="user-filters">
        <div className="user-search">
          <Icon name="search" />
          <input type="search" aria-label="Rechercher par nom ou e-mail" placeholder="Rechercher par nom ou e-mail"
            maxLength={255} value={search} onChange={e => setSearch(e.target.value)} />
        </div>
        <select aria-label="Filtrer par rôle" value={role} onChange={e => { setRole(e.target.value); setOffset(0); }}>
          <option value="">Tous les rôles</option>
          <option value="admin">Administrateurs</option><option value="operator">Opérateurs</option>
        </select>
        <select aria-label="Filtrer par statut" value={active} onChange={e => { setActive(e.target.value); setOffset(0); }}>
          <option value="">Tous les statuts</option>
          <option value="true">Actifs</option><option value="false">Désactivés</option>
        </select>
        <button className="icon-btn" title="Actualiser" aria-label="Actualiser les comptes" onClick={() => void reload()}><Icon name="refresh" /></button>
      </div>
      <Problem error={error} />
      {!data ? !error && <Loading /> : data.items.length === 0 ? (
        <div className="empty">Aucun utilisateur trouvé. <button className="link" onClick={reset}>Effacer les filtres</button></div>
      ) : <>
        <table aria-label="Comptes">
          <thead><tr><th>Utilisateur</th><th>Rôle</th><th>Statut</th><th>Créé le</th><th className="center">Actions</th></tr></thead>
          <tbody>{data.items.map(account => {
            const name = account.full_name?.trim() || account.email;
            const initials = name.split(/\s+/).slice(0, 2).map(s => s[0]).join("").toUpperCase();
            return <tr key={account.id}>
              <td><div className="user-name">
                <span className="avatar" aria-hidden="true">{initials}</span>
                <div><b>{name}</b>{current.id === account.id && <small> (vous)</small>}
                  {name !== account.email && <span>{account.email}</span>}
                </div>
              </div></td>
              <td><span className={"env user-role " + account.role}>{roles[account.role]}</span></td>
              <td><Status value={account.is_active ? ["Actif", "ok"] : ["Désactivé", "bad"]} /></td>
              <td className="muted"><time dateTime={account.created_at}>{day.format(new Date(account.created_at))}</time></td>
              <td><AccountMenu account={account} activeAdmins={data.counts.active_admins} open={setAction} /></td>
            </tr>;
          })}</tbody>
        </table>
        <div className="pager">
          <span aria-live="polite">{offset + 1} à {offset + data.items.length} sur {data.total}</span>
          {data.total > limit && <>
            <button className="btn" disabled={!offset} onClick={() => setOffset(offset - limit)}>Précédent</button>
            <button className="btn" disabled={offset + limit >= data.total} onClick={() => setOffset(offset + limit)}>Suivant</button>
          </>}
        </div>
      </>}
    </section>
    {action && <AccountDialog action={action} onCancel={() => setAction(null)} onSaved={saved} />}
  </>;
}

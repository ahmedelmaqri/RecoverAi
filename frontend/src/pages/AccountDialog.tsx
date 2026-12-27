import { useEffect, useRef, useState, type FormEvent } from "react";
import { request, type Account, type User } from "../api";
import { Icon } from "../components/Brand";
import { Problem } from "../components/ui";
import { useAction, useUser } from "../hooks";
import { accountRequest, roles, type AccountAction } from "../userManagement";

const labels = {
  create: ["Ajouter un utilisateur", "Créer le compte", "Compte créé"],
  edit: ["Modifier le profil", "Enregistrer", "Profil mis à jour"],
  password: ["Réinitialiser le mot de passe", "Réinitialiser", "Mot de passe réinitialisé"],
  role: ["Changer le rôle", "Confirmer le rôle", "Rôle mis à jour"],
  delete: ["Supprimer le compte", "Supprimer", "Compte supprimé"],
  disable: ["Désactiver le compte", "Désactiver", "Compte désactivé"],
  enable: ["Réactiver le compte", "Réactiver", "Compte réactivé"],
};

export function AccountDialog({ action, onCancel, onSaved }: {
  action: AccountAction;
  onCancel: () => void;
  onSaved: (message: string, account: Account | null) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const current = useUser();
  const { busy, error, run } = useAction();
  const { kind, account } = action;
  const [role, setRole] = useState<User["role"]>(account?.role ?? "operator");
  const mode = kind === "toggle" ? account.is_active ? "disable" : "enable" : kind;
  const [title, submit, success] = labels[mode];
  const danger = mode === "delete" || mode === "disable";
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    void run(async () => {
      const { method, path, body } = accountRequest(action, form);
      const updated = await request<Account | null>(method, path, body);
      onSaved(success + " · " + (updated?.email ?? account?.email), updated);
    });
  }

  return (
    <dialog className="account-dialog" ref={dialog} aria-labelledby="account-title"
      onCancel={e => { e.preventDefault(); if (!busy) onCancel(); }}>
      <form onSubmit={save}>
        <header className="row">
          <h2 id="account-title">{title}</h2>
          <button className="icon-btn" type="button" aria-label="Fermer" disabled={busy} onClick={onCancel}><Icon name="close" /></button>
        </header>
        {account && kind !== "edit" && <p className="account-target">{account.full_name && <b>{account.full_name} · </b>}{account.email}</p>}
        <fieldset disabled={busy}>
          {(kind === "create" || kind === "edit") && <>
            <label>Nom complet <small className="muted">(facultatif)</small>
              <input name="full_name" defaultValue={account?.full_name ?? ""} maxLength={100} autoComplete="off" />
            </label>
            <label>Adresse e-mail
              <input type="email" name="email" defaultValue={account?.email} readOnly={!!account} required maxLength={255} autoComplete="off" />
            </label>
          </>}
          {(kind === "create" || kind === "role") && <>
            <label>Rôle
              <select name="role" value={role} onChange={e => setRole(e.target.value as User["role"])}>
                <option value="operator">{roles.operator}</option>
                <option value="admin">{roles.admin}</option>
              </select>
            </label>
            <p className="muted small">{role === "admin"
              ? "Peut gérer les comptes, modifier les politiques et approuver des remédiations sensibles."
              : "Peut suivre les services, gérer les incidents et demander une remédiation."}</p>
            {kind === "role" && account.id === current.id && role !== current.role &&
              <p className="blocked">Vous perdrez immédiatement votre accès à l’administration.</p>}
          </>}
          {kind === "create" && <label>Statut
            <select name="status"><option value="active">Actif</option><option value="inactive">Désactivé</option></select>
          </label>}
          {(kind === "create" || kind === "password") && <>
            <label>{kind === "create" ? "Mot de passe" : "Nouveau mot de passe"}
              <input type="password" name="password" autoComplete="new-password" required minLength={12} maxLength={128} aria-describedby="password-limit" />
            </label>
            <p id="password-limit" className="muted small">Entre 12 et 128 caractères.</p>
            <label>Confirmer le mot de passe
              <input type="password" name="confirmation" autoComplete="new-password" required minLength={12} maxLength={128} />
            </label>
          </>}
          {mode === "delete" && <p>La suppression est définitive. Pour suspendre temporairement l’accès, désactivez le compte.</p>}
          {mode === "disable" && <p>Cet utilisateur perdra son accès à RecoverAI. Vous pourrez réactiver son compte à tout moment.</p>}
          {mode === "enable" && <p>Cet utilisateur pourra de nouveau se connecter avec le rôle « {roles[account!.role]} ».</p>}
        </fieldset>
        <Problem error={error} />
        <footer className="row">
          <button type="button" className="btn" disabled={busy} onClick={onCancel}>Annuler</button>
          <button className={danger ? "btn danger" : "btn primary"} disabled={busy || (kind === "role" && role === account.role)}>
            {busy ? "Enregistrement…" : submit}
          </button>
        </footer>
      </form>
    </dialog>
  );
}

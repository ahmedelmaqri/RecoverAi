import { Brand, Icon, ThemeButton } from "../components/Brand";
import { useState, type FormEvent } from "react";
import { get, post, session, type User } from "../api";
import { useAction } from "../hooks";
import { Problem } from "../components/ui";

export function Login({ onLogin, expired }: { onLogin: (user: User) => void; expired: boolean }) {
  const [visible, setVisible] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const { access_token } = await post<{ access_token: string }>("/auth/login", { email, password });
      session.set(access_token);
      onLogin(await get<User>("/auth/me"));
    });
  };

  return (
    <main className="login">
      <div className="login-panel">
        <header><Brand /><ThemeButton /></header>
        <form onSubmit={submit}>
          <h1>Connexion</h1>
          <p className="muted">Accédez à votre espace de supervision.</p>
          {expired && !error && <p className="problem" role="status">Session expirée. Reconnectez-vous.</p>}
          <label htmlFor="email">Adresse e-mail</label>
          <div className="field">
            <Icon name="mail" />
            <input id="email" type="email" placeholder="vous@entreprise.fr" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} />
          </div>
          <label htmlFor="password">Mot de passe</label>
          <div className="field">
            <Icon name="lock" />
            <input id="password" type={visible ? "text" : "password"} placeholder="••••••••" autoComplete="current-password" required minLength={8} value={password} onChange={e => setPassword(e.target.value)} />
            <button type="button" className="icon-btn" aria-label={visible ? "Masquer le mot de passe" : "Afficher le mot de passe"} onClick={() => setVisible(!visible)}>
              <Icon name={visible ? "hidden" : "eye"} />
            </button>
          </div>
          <Problem error={error} />
          <button className="btn primary" disabled={busy}>{busy ? "Connexion…" : "Se connecter"}<Icon name="arrow" /></button>
        </form>
      </div>
      <aside className="login-art">
        <img src="/infrastructure.svg" alt="" />
        <div><h2>Supervision et rétablissement</h2>
          <p>Surveillez vos conteneurs Docker, identifiez les incidents et suivez les réparations.</p>
        </div>
      </aside>
    </main>
  );
}

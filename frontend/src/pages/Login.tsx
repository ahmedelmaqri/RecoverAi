import { useState, type FormEvent } from "react";
import { get, post, session, type User } from "../api";
import { useAction } from "../hooks";
import { Problem } from "../components/ui";

export function Login({ onLogin, expired }: { onLogin: (user: User) => void; expired: boolean }) {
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
      <svg viewBox="0 0 640 120" className="login-trace" aria-hidden="true">
        <path className="up" d="M0 30H210" /><path className="down" d="M210 30V96H380" /><path className="up" d="M380 96V30H640" />
      </svg>
      <form onSubmit={submit}>
        <h1>RecoverAI</h1>
        <p className="muted">Surveillance et rétablissement des applications Docker</p>
        {expired && !error && <p className="problem" role="status">Session expirée. Reconnectez-vous.</p>}
        <label htmlFor="email">Adresse e-mail</label>
        <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <label htmlFor="password">Mot de passe</label>
        <input id="password" type="password" autoComplete="current-password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
        <Problem error={error} />
        <button className="btn primary" disabled={busy}>{busy ? "Connexion…" : "Se connecter"}</button>
      </form>
    </main>
  );
}

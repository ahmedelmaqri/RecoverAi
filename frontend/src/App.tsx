import { useNotifications } from "./components/Notifications";
import { Brand, Icon, ThemeButton, type IconName } from "./components/Brand";
import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes } from "react-router-dom";
import { get, post, session, SESSION_EXPIRED, type Approval, type Page, type Preferences, type User } from "./api";
import { Loading } from "./components/ui";
import { useApi, UserContext } from "./hooks";
import { Infrastructure } from "./pages/Infrastructure";
import { Applications } from "./pages/Applications";
import { Approvals } from "./pages/Approvals";
import { Audit } from "./pages/Audit";
import { Faults } from "./pages/Faults";
import { IncidentPage } from "./pages/IncidentPage";
import { Incidents } from "./pages/Incidents";
import { Login } from "./pages/Login";
import { Logs } from "./pages/Logs";
import { Overview } from "./pages/Overview";
import { ResultsPage } from "./pages/ResultsPage";
import { Users } from "./pages/Users";
import { Environments } from "./pages/Environments";
import { Settings } from "./pages/Settings";
import { MachineLearning } from "./pages/MachineLearning";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(!!session.get());
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    const expire = () => { setUser(null); setExpired(true); };
    window.addEventListener(SESSION_EXPIRED, expire);
    if (session.get()) get<User>("/auth/me").then(setUser).catch(() => undefined).finally(() => setChecking(false));
    return () => window.removeEventListener(SESSION_EXPIRED, expire);
  }, []);

  if (checking) return <Loading />;
  if (!user) return <Login expired={expired} onLogin={(u) => { setExpired(false); setUser(u); }} />;

  const logout = async () => {
    await post("/auth/logout").catch(() => undefined);
    session.clear();
    setUser(null);
  };

  return (
    <UserContext.Provider value={user}>
      <BrowserRouter>
        <Shell user={user} onLogout={() => void logout()} onUserChange={setUser} />
      </BrowserRouter>
    </UserContext.Provider>
  );
}

function Shell({ user, onLogout, onUserChange }: { user: User; onLogout: () => void; onUserChange: (user: User) => void }) {
  const admin = user.role === "admin";
  const preferences = useApi<Preferences>("/settings", 15000);
  const { bell, center } = useNotifications(preferences.data?.notifications_enabled ?? true);
  const pending = useApi<Page<Approval>>(admin ? "/approvals?status=PENDING&limit=1" : null, 2000);
  const waiting = pending.data?.total ?? 0;
  const menu = useRef<HTMLDialogElement>(null);
  const name = user.full_name || user.email;
  const initials = name.split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();
  const item = (path: string, icon: IconName, label: string, count = 0) => (
    <NavLink to={path} onClick={() => menu.current?.close()}>
      <Icon name={icon} />{label}{count > 0 && <span className="count">{count}</span>}
    </NavLink>
  );
  const navigation = (
    <nav aria-label="Principal">
      <h2>Supervision</h2>
      {item("/", "home", "Vue d’ensemble")}
      {item("/infrastructure", "map", "Infrastructure")}
      {item("/applications", "layers", "Applications")}
      {item("/incidents", "incident", "Incidents")}
      {admin && item("/logs", "terminal", "Logs en direct")}
      {admin && item("/approbations", "approval", "Approbations", waiting)}
      <h2>Analyse</h2>
      {item("/pannes", "lab", "Pannes de test")}
      {item("/machine-learning", "forest", "Machine Learning")}
      {item("/resultats", "chart", "Résultats")}
      <h2>{admin ? "Administration" : "Configuration"}</h2>
      {admin && item("/utilisateurs", "users", "Utilisateurs")}
      {item("/environnements", "server", "Environnements")}
      {admin && item("/parametres", "settings", "Paramètres")}
      {admin && item("/audit", "audit", "Journal d’audit")}
    </nav>
  );
  const account = (
    <div className="account">
      <span className="avatar">{initials}</span>
      <div><b title={name}>{name}</b><small>{admin ? "Administrateur" : "Opérateur"}</small></div>
      <button className="icon-btn" aria-label="Se déconnecter" title="Se déconnecter" onClick={onLogout}><Icon name="logout" /></button>
    </div>
  );
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sidebar-brand"><NavLink to="/"><Brand /></NavLink>{bell}</div>
        {navigation}
        <ThemeButton />
        {account}
      </aside>
      <header className="mobile-top">
        <button className="icon-btn" aria-label="Ouvrir le menu" onClick={() => menu.current?.showModal()}><Icon name="menu" /></button>
        <Brand /><div className="row">{bell}<ThemeButton /></div>
      </header>
      <dialog ref={menu} aria-label="Navigation" onClick={e => { if (e.target === menu.current) menu.current.close(); }}>
        <div className="drawer">
          <div className="row"><Brand /><button className="icon-btn" aria-label="Fermer le menu" onClick={() => menu.current?.close()}><Icon name="close" /></button></div>
          {navigation}
          {account}
        </div>
      </dialog>
      {center}
      <main className="page">
        <Routes>
          <Route path="/" element={<Overview preferences={preferences.data} />} />
          <Route path="/incidents" element={<Incidents />} />
          <Route path="/incidents/:id" element={<IncidentPage />} />
          <Route path="/approbations" element={admin ? <Approvals /> : <Navigate to="/" replace />} />
          <Route path="/infrastructure" element={<Infrastructure interval={preferences.data?.collection_interval_seconds} />} />
          <Route path="/logs" element={admin ? <Logs /> : <Navigate to="/" replace />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/pannes" element={<Faults />} />
          <Route path="/resultats" element={<ResultsPage />} />
          <Route path="/machine-learning" element={<MachineLearning />} />
          <Route path="/utilisateurs" element={admin ? <Users onUserChange={onUserChange} /> : <Navigate to="/" replace />} />
          <Route path="/environnements" element={<Environments />} />
          <Route path="/parametres" element={admin ? <Settings {...preferences} /> : <Navigate to="/" replace />} />
          <Route path="/audit" element={admin ? <Audit /> : <Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes } from "react-router-dom";
import { get, post, session, SESSION_EXPIRED, type Approval, type Page, type User } from "./api";
import { Loading } from "./components/ui";
import { useApi, UserContext } from "./hooks";
import { Applications } from "./pages/Applications";
import { Approvals } from "./pages/Approvals";
import { Audit } from "./pages/Audit";
import { Faults } from "./pages/Faults";
import { IncidentPage } from "./pages/IncidentPage";
import { Incidents } from "./pages/Incidents";
import { Login } from "./pages/Login";
import { Overview } from "./pages/Overview";
import { ResultsPage } from "./pages/ResultsPage";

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
        <Shell user={user} onLogout={() => void logout()} />
      </BrowserRouter>
    </UserContext.Provider>
  );
}

function Shell({ user, onLogout }: { user: User; onLogout: () => void }) {
  const admin = user.role === "admin";
  const pending = useApi<Page<Approval>>(admin ? "/approvals?status=PENDING&limit=1" : null, 2000);
  const waiting = pending.data?.total ?? 0;
  return (
    <>
      <header className="top">
        <NavLink to="/" className="brand">RecoverAI</NavLink>
        <nav aria-label="Principal">
          <NavLink to="/" end>État</NavLink>
          <NavLink to="/incidents">Incidents</NavLink>
          {admin && <NavLink to="/approbations">Approbations{waiting > 0 && <span className="count">{waiting}</span>}</NavLink>}
          <NavLink to="/applications">Applications</NavLink>
          <NavLink to="/pannes">Pannes de test</NavLink>
          <NavLink to="/resultats">Résultats</NavLink>
          {admin && <NavLink to="/audit">Audit</NavLink>}
        </nav>
        <div className="who">
          <span>{user.full_name || user.email} <span className="muted">{admin ? "Admin" : "Operator"}</span></span>
          <button className="link" onClick={onLogout}>Se déconnecter</button>
        </div>
      </header>
      <main className="page">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/incidents" element={<Incidents />} />
          <Route path="/incidents/:id" element={<IncidentPage />} />
          <Route path="/approbations" element={admin ? <Approvals /> : <Navigate to="/" replace />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/pannes" element={<Faults />} />
          <Route path="/resultats" element={<ResultsPage />} />
          <Route path="/audit" element={admin ? <Audit /> : <Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}

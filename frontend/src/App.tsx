import { BrowserRouter, Routes, Route, Link } from "react-router-dom";

export default function App() {
  return (
    <BrowserRouter>
      <div style={{ padding: "1rem" }}>
        <header>
          <h1>RecoverAI</h1>
          <nav>
            <Link to="/">Accueil</Link>
          </nav>
        </header>
        <main style={{ marginTop: "1rem" }}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/health" element={<HealthCheck />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

function Home() {
  return (
    <div>
      <h2>Bienvenue sur RecoverAI</h2>
      <p>La supervision intelligente des incidents est en construction.</p>
    </div>
  );
}

function HealthCheck() {
  return (
    <div>
      <h2>Point de santé</h2>
      <p>Contacte le backend pour vérifier qu'il est accessible.</p>
    </div>
  );
}

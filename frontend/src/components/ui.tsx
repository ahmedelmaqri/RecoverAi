import type { ReactNode } from "react";
import type { ApiError } from "../api";
import { Icon, type IconName } from "./Brand";
import type { Tone } from "../labels";

export function Status({ value }: { value: [string, Tone] | undefined }) {
  const [label, tone] = value ?? ["Inconnu", "idle"];
  return <span className={`status ${tone}`}>{label}</span>;
}

export function PageHead({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="page-head">
      <h1>{title}</h1>
      {children}
    </header>
  );
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="section">
      <div className="section-head">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function Problem({ error }: { error: ApiError | string | null }) {
  if (!error) return null;
  return <p className="problem" role="alert">{typeof error === "string" ? error : error.message}</p>;
}

export function EmptyPanel({ icon, title, children }: { icon: IconName; title: string; children: ReactNode }) {
  return <section className="empty empty-panel">
    <span className="tile-icon"><Icon name={icon} size={24} /></span>
    <h2>{title}</h2>
    <p>{children}</p>
  </section>;
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;
export const Loading = () => <p className="empty">Chargement…</p>;

export function Pager({ total, limit, offset, onChange }: {
  total: number; limit: number; offset: number; onChange: (offset: number) => void;
}) {
  if (total <= limit) return null;
  return (
    <nav className="pager" aria-label="Pages">
      <button className="btn" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        Plus récents
      </button>
      <span>{offset + 1} à {Math.min(offset + limit, total)} sur {total}</span>
      <button className="btn" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
        Plus anciens
      </button>
    </nav>
  );
}

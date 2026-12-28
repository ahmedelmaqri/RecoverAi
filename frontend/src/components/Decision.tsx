import { useState } from "react";
import { post, type Approval } from "../api";
import { useAction } from "../hooks";
import { cause, ENVIRONMENT, RISK, score } from "../labels";
import { Problem } from "./ui";

/** Décision de l'Admin : ce qui serait exécuté, pourquoi, puis approuver ou refuser avec un motif. */
export function Decision({ approval, onDone, showCause = true }: { approval: Approval; onDone: () => void; showCause?: boolean }) {
  const { busy, error, run } = useAction();
  const [refusing, setRefusing] = useState(false);
  const [reason, setReason] = useState("");
  const { remediation: r } = approval;
  const stop = r.logs.find(entry => entry.kind === "docker_stop")?.message;
  const warning = r.logs.find(entry => entry.kind === "approval_warning")?.message;

  const decide = async (path: string, body: unknown) => {
    await run(() => post(`/approvals/${approval.id}/${path}`, body));
    onDone(); // même en cas d'erreur : la demande a pu être annulée entre-temps
  };

  return (
    <div className="decision">
      <p className="decision-what">
        {r.action_name} <b>{r.container_name}</b>
      </p>
      <p className="muted">
        {RISK[r.risk_level]}, environnement {ENVIRONMENT[approval.environment]?.toLowerCase() ?? approval.environment}.
        {stop && ` ${stop}`}
        {!stop && showCause && approval.cause && ` Cause probable : ${cause(approval.cause).toLowerCase()} (score indicatif ${score(approval.cause_score ?? 0)}).`}
        {" "}Les conditions seront revérifiées juste avant l'action.
      </p>
      {warning && <p className="notice" role="note">{warning}</p>}
      {refusing ? (
        <form onSubmit={(e) => { e.preventDefault(); void decide("reject", { comment: reason.trim() }); }}>
          <label htmlFor={`reason-${approval.id}`}>Motif du refus</label>
          <textarea id={`reason-${approval.id}`} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
          <div className="row">
            <button className="btn danger" disabled={busy || reason.trim().length < 3}>Refuser</button>
            <button type="button" className="btn" onClick={() => setRefusing(false)}>Revenir</button>
          </div>
        </form>
      ) : (
        <div className="row">
          <button className="btn primary" disabled={busy} onClick={() => void decide("approve", {})}>Approuver</button>
          <button className="btn" disabled={busy} onClick={() => setRefusing(true)}>Refuser</button>
        </div>
      )}
      <Problem error={error} />
    </div>
  );
}

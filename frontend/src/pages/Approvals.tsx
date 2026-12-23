import { Link } from "react-router-dom";
import type { Approval, Page } from "../api";
import { Decision } from "../components/Decision";
import { Empty, Loading, PageHead, Problem, Section, Status } from "../components/ui";
import { useApi } from "../hooks";
import { APPROVAL_STATUS, date } from "../labels";

export function Approvals() {
  const { data, error, reload } = useApi<Page<Approval>>("/approvals?limit=50", 4000);
  if (!data) return error ? <Problem error={error} /> : <Loading />;
  const pending = data.items.filter((a) => a.status === "PENDING");
  const past = data.items.filter((a) => a.status !== "PENDING");
  return (
    <>
      <PageHead title="Approbations" />
      <Problem error={error} />
      {pending.length === 0 ? <Empty>Aucune demande en attente. En production, chaque réparation passera par ici.</Empty> : pending.map((a) => (
        <section className="callout" key={a.id}>
          <h2><Link to={`/incidents/${a.remediation.incident_id}`}>{a.incident_title}</Link></h2>
          <Decision approval={a} onDone={() => void reload()} />
        </section>
      ))}
      {past.length > 0 && (
        <Section title="Demandes traitées">
          <div className="scroll">
            <table>
              <thead><tr><th>Action</th><th>Incident</th><th>Décision</th><th>Date</th><th>Commentaire</th></tr></thead>
              <tbody>
                {past.map((a) => (
                  <tr key={a.id}>
                    <td>{a.remediation.action_name} <b>{a.remediation.container_name}</b></td>
                    <td><Link to={`/incidents/${a.remediation.incident_id}`}>n° {a.remediation.incident_id}</Link></td>
                    <td><Status value={APPROVAL_STATUS[a.status]} /></td>
                    <td className="nowrap">{a.decided_at && date(a.decided_at)}</td>
                    <td>{a.comment ?? a.remediation.error ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </>
  );
}

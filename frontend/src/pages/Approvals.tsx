import { Link } from "react-router-dom";
import type { Approval, Page } from "../api";
import { Decision } from "../components/Decision";
import { EmptyPanel, Loading, PageHead, Problem, Section, Status } from "../components/ui";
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
      {pending.length === 0 ? <EmptyPanel icon="approval" title="Aucune demande en attente">Les réparations qui nécessitent votre accord apparaîtront ici.</EmptyPanel> : pending.map((a) => (
        <section className="callout" key={a.id}>
          <h2><Link to={`/incidents/${a.remediation.incident_id}`}>{a.incident_title}</Link></h2>
          <Decision approval={a} onDone={() => void reload()} />
        </section>
      ))}
      {past.length > 0 && (
        <Section title="Demandes traitées">
          <div className="scroll">
            <table className="responsive">
              <thead><tr><th>Action</th><th>Incident</th><th>Décision</th><th>Date</th><th>Commentaire</th></tr></thead>
              <tbody>
                {past.map((a) => (
                  <tr key={a.id}>
                    <td>{a.remediation.action_name} <b>{a.remediation.container_name}</b></td>
                    <td data-label="Incident"><Link to={`/incidents/${a.remediation.incident_id}`}>n° {a.remediation.incident_id}</Link></td>
                    <td data-label="Décision"><Status value={APPROVAL_STATUS[a.status]} /></td>
                    <td data-label="Date" className="nowrap">{a.decided_at && date(a.decided_at)}</td>
                    <td data-label="Commentaire">{a.comment ?? a.remediation.error ?? "—"}</td>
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

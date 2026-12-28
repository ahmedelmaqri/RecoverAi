import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { post, type IncidentNotice, type NoticePage } from "../api";
import { useAction, useApi, useUser } from "../hooks";
import { date } from "../labels";
import { Icon, type IconName } from "./Brand";
import { EmptyPanel, Loading, Pager, Problem } from "./ui";
import "./activity.css";

const feed = "/notifications?limit=15";
const labels: Record<string, [string, IconName, string]> = {
  DETECTED: ["Nouvel incident", "incident", "bad"],
  AWAITING_APPROVAL: ["Approbation demandée", "approval", "warn"],
  REOPENED: ["Incident rouvert", "refresh", "bad"],
  INVESTIGATING: ["Réparation à examiner", "wrench", "warn"],
  RESOLVED: ["Incident résolu", "check", "ok"],
};

function Notice({ item, visit }: { item: IncidentNotice; visit: () => void }) {
  const [label, icon, tone] = labels[item.to_status] ?? ["Incident mis à jour", "bell", "busy"];
  const admin = useUser().role === "admin";
  return <Link className="notice-link" to={`/incidents/${item.incident_id}`} onClick={visit}>
    <span className={`activity-icon ${tone}`}><Icon name={icon} /></span>
    <span>
      <strong>{!admin && item.to_status === "AWAITING_APPROVAL" ? "Approbation admin demandée" : label}</strong>
      <span>{item.title}</span>
      <small>{item.application} · n° {item.incident_id} · <time dateTime={item.created_at}>{date(item.created_at)}</time></small>
    </span>
  </Link>;
}

export function useNotifications(enabled = true) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const [onlyUnread, filter] = useState(false);
  const [toast, setToast] = useState<IncidentNotice>();
  const last = useRef<number>();
  const action = useAction();
  const latest = useApi<NoticePage>(feed, 5000);
  const separate = open && (onlyUnread || offset > 0);
  const filtered = useApi<NoticePage>(separate ? `${feed}&unread_only=${onlyUnread}&offset=${offset}` : null, 5000);
  const { data, error } = separate ? filtered : latest;
  const count = latest.data?.unread ?? 0;
  const newest = latest.data?.items[0];

  useEffect(() => {
    if (!latest.data) return;
    if (toast && latest.data.items.some(n => n.id === toast.id && n.read)) setToast(undefined);
    if (!enabled && toast) setToast(undefined);
    if (enabled && newest && last.current !== undefined && newest.id > last.current && !newest.read && !open) setToast(newest);
    last.current = Math.max(last.current ?? 0, newest?.id ?? 0);
  }, [latest.data, newest, open, toast, enabled]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(undefined), 8000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    if (data && offset && offset >= data.total) setOffset(0);
  }, [data, offset]);

  function mark(id: number, through = false) {
    void action.run(async () => {
      await post("/notifications/read", { event_id: id, through });
      await Promise.all([latest.reload(), filtered.reload()]);
    });
  }
  function visit(item: IncidentNotice) {
    if (!item.read) mark(item.id);
    dialog.current?.close();
    window.scrollTo(0, 0);
    setToast(undefined);
  }
  const bell = <button className="icon-btn notice-bell" aria-haspopup="dialog"
    aria-label={`Notifications, ${count} non lues`} title="Notifications" onClick={() => {
      setToast(undefined);
      setOpen(true);
      dialog.current?.showModal();
      dialog.current?.scrollTo(0, 0);
      void latest.reload();
    }}>
    <Icon name="bell" size={21} />
    {enabled && count > 0 && <span>{count > 99 ? "99+" : count}</span>}
  </button>;
  const center = <>
    <dialog ref={dialog} className="notice-panel" aria-label="Notifications"
      onClose={() => { setOpen(false); setOffset(0); filter(false); }}
      onClick={e => { if (e.target === dialog.current) dialog.current.close(); }}>
      <div className="notice-body">
        <header>
          <div className="row">
            <h2>Notifications</h2>
            <button className="icon-btn" aria-label="Fermer les notifications" onClick={() => dialog.current?.close()}><Icon name="close" /></button>
          </div>
          <div className="row">
            <div className="switch" role="group" aria-label="Filtrer les notifications">
              {[false, true].map(value => <button key={String(value)} aria-pressed={value === onlyUnread}
                onClick={() => { filter(value); setOffset(0); }}>{value ? `Non lues (${count})` : "Toutes"}</button>)}
            </div>
            {!!count && newest && <button className="link" disabled={action.busy}
              onClick={() => mark(newest.id, true)}>Tout marquer comme lu</button>}
          </div>
        </header>
        <Problem error={action.error ?? error} />
        {!data ? !error && <Loading /> : data.items.length === 0 ?
          <EmptyPanel icon="bell" title={onlyUnread ? "Tout est lu" : "Aucune notification"}>
            Les nouveaux incidents et les demandes d’approbation apparaîtront ici.
          </EmptyPanel> :
          <ul>{data.items.map(item =>
            <li key={item.id} className={item.read ? "" : "unread"}>
              <Notice item={item} visit={() => visit(item)} />
              {!item.read && <button className="icon-btn mark-one" disabled={action.busy} onClick={() => mark(item.id)}
                title="Marquer comme lu" aria-label={`Marquer comme lu · incident n° ${item.incident_id}`}><Icon name="check" size={17} /></button>}
            </li>)}</ul>}
        {data && <Pager {...data} onChange={value => { setOffset(value); dialog.current?.scrollTo(0, 0); }} />}
      </div>
    </dialog>
    <div role="status" aria-live="polite">
      {enabled && toast && !open && <div className="notice-toast">
        <Notice item={toast} visit={() => visit(toast)} />
        <button className="icon-btn" aria-label="Masquer la notification" onClick={() => setToast(undefined)}><Icon name="close" size={17} /></button>
      </div>}
    </div>
  </>;
  return { bell, center };
}

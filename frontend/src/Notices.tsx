import { useCallback, useEffect, useState } from "react";
import { api, Notice } from "./api";

export default function Notices({ onOpen }: { onOpen: () => void }) {
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<Notice[]>([]);
  const [open, setOpen] = useState(false);
  const load = useCallback(() => api.notices().then((r) => { setUnread(r.unread); setItems(r.items); }).catch(() => undefined), []);
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  const read = async (n: Notice) => { if (!n.read) { await api.readNotice(n.id).catch(() => undefined); load(); } setOpen(false); onOpen(); };
  return (
    <span style={{ position: "relative" }}>
      <button className="btn" id="notices-btn" aria-expanded={open} onClick={() => { setOpen(!open); load(); }}>Notices{unread > 0 && <b id="notices-count"> ({unread})</b>}</button>
      {open && (
        <div className="card" role="region" aria-label="Notices" style={{ position: "absolute", right: 0, top: 40, width: 340, maxHeight: 420, overflow: "auto", zIndex: 30, margin: 0 }}>
          <div className="row"><b>Notices</b><span className="spacer" />{unread > 0 && <button className="link" onClick={async () => { await api.readAllNotices(); load(); }}>Mark all read</button>}</div>
          {items.length === 0 && <p className="muted">Nothing yet.</p>}
          {items.map((n) => (
            <p key={n.id} style={{ margin: "10px 0", fontWeight: n.read ? 400 : 700, cursor: "pointer" }} onClick={() => read(n)}>
              {n.message}<br /><small className="muted">{new Date(n.created_at).toLocaleString()}</small>
            </p>
          ))}
        </div>
      )}
    </span>
  );
}

import { useCallback, useEffect, useState } from "react";
import { NoticeMenu } from "@aadi/web-ui";
import { api, Notice } from "./api";

export default function Notices({ onOpen }: { onOpen: () => void }) {
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<Notice[]>([]);
  const load = useCallback(() => api.notices().then((r) => { setUnread(r.unread); setItems(r.items); }).catch(() => undefined), []);
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  return (
    <NoticeMenu bell unread={unread} onOpen={load}
      items={items.map((n) => ({ id: n.id, message: n.message, time: new Date(n.created_at).toLocaleString(), read: n.read }))}
      onMarkAllRead={async () => { await api.readAllNotices(); load(); }}
      onOpenItem={async (n) => { if (!n.read) { await api.readNotice(n.id).catch(() => undefined); load(); } onOpen(); }} />
  );
}

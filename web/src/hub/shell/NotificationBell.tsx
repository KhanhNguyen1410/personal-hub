import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { type HubNotification, useMarkRead, useNotifications } from "../approvals/api";

export function NotificationBell() {
  const notifications = useNotifications();
  const markRead = useMarkRead();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const unread = notifications.data?.unread ?? 0;
  const items = notifications.data?.items ?? [];

  async function choose(item: HubNotification) {
    if (!item.read_at) markRead.mutate(item.id);
    if (item.approval_id) {
      setOpen(false);
      await navigate({ to: "/approvals" });
    }
  }

  return (
    <div className="bell">
      <button
        type="button"
        aria-expanded={open}
        aria-label={unread > 0 ? `Thông báo: ${unread} chưa đọc` : "Thông báo"}
        onClick={() => setOpen((value) => !value)}
      >
        🔔{unread > 0 && <span className="badge">{unread}</span>}
      </button>
      {open && (
        <div className="bell__panel">
          {items.length === 0 ? (
            <p>Chưa có thông báo.</p>
          ) : (
            <ul aria-label="Thông báo" className="bell__list">
              {items.map((item) => (
                <li key={item.id} data-unread={!item.read_at}>
                  <button type="button" onClick={() => choose(item)}>
                    <strong>{item.title}</strong>
                    {item.body && <span>{item.body}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

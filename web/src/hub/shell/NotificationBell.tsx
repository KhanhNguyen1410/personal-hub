import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { type HubNotification, useMarkRead, useNotifications } from "../approvals/api";

function BellIcon() {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7 2.5 7h-17S6 15 6 9M10 20h4" />
    </svg>
  );
}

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
      await navigate({ to: "/engine", search: { approval: item.approval_id } });
    }
  }

  return (
    <div className="bell">
      <button
        type="button"
        className="bell__button"
        aria-expanded={open}
        aria-label={unread > 0 ? `Thông báo: ${unread} chưa đọc` : "Thông báo"}
        onClick={() => setOpen((value) => !value)}
      >
        <BellIcon />
        {unread > 0 && <span className="badge">{unread}</span>}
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

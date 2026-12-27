import { Link } from "@tanstack/react-router";
import { whenText } from "../time";
import { APPROVALS_SHOWN, type Approval } from "./api";
import { type RequestState, reachedAt, stateOf } from "./state";

const STATES: Record<RequestState, { label: string; icon: string }> = {
  waiting: { label: "Chờ bạn duyệt", icon: "M7 2.5v5.5M7 11.4v.1" },
  approved: { label: "Đã duyệt", icon: "M2 7.5l3.5 3.5L12 3.5" },
  rejected: { label: "Đã từ chối", icon: "M3 3l8 8M11 3l-8 8" },
  expired: { label: "Đã hết hạn", icon: "M7 1.5a5.5 5.5 0 1 0 .01 0M7 4v3.2l2 1.3" },
};

interface RowProps {
  approval: Approval;
  open: boolean;
  now: number;
  onChoose: () => void;
}

function RequestRow({ approval, open, now, onChoose }: RowProps) {
  const state = stateOf(approval, now);
  const { label, icon } = STATES[state];
  const at = reachedAt(approval, state);
  return (
    <li>
      {/* Thẻ đang mở có thể là mặc định, khi URL chưa nêu id; Router không biết điều đó nên phải tự
          đặt aria-current. `resetScroll`: bấm một dòng ở cuối danh sách thì trang đứng yên. */}
      <Link
        to="/engine"
        search={{ approval: approval.id }}
        resetScroll={false}
        onClick={onChoose}
        aria-current={open ? "page" : undefined}
      >
        <span className="request-list__title">{approval.title}</span>
        <span className="request-list__state" data-state={state}>
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path d={icon} />
          </svg>
          <span>{label}</span>
          <time dateTime={at}>{whenText(at, new Date(now))}</time>
        </span>
      </Link>
    </li>
  );
}

interface ListProps {
  items: Approval[];
  openId?: string;
  now: number;
  onChoose: () => void;
}

export function RequestList(props: ListProps) {
  return (
    <nav aria-label="Danh sách yêu cầu" className="request-list">
      <h2>Yêu cầu</h2>
      <ul>
        {props.items.map((approval) => (
          <RequestRow
            key={approval.id}
            approval={approval}
            open={approval.id === props.openId}
            now={props.now}
            onChoose={props.onChoose}
          />
        ))}
      </ul>
      {props.items.length >= APPROVALS_SHOWN && (
        <p className="state">Chỉ hiện {APPROVALS_SHOWN} yêu cầu gần nhất.</p>
      )}
    </nav>
  );
}

import { momentText } from "../time";
import { ApprovalCard } from "./ApprovalCard";
import type { Approval } from "./api";
import { type RequestState, reachedAt, stateOf } from "./state";

const MARKS: Record<RequestState, string> = {
  waiting: "2",
  approved: "✓",
  rejected: "✕",
  expired: "–",
};

function Moment({ at, now }: { at: string; now: number }) {
  return <time dateTime={at}>{momentText(at, new Date(now))}</time>;
}

/** One request: when it was asked, by which workflow, and the decision. Give it `key={approval.id}`. */
export function RequestDetail({ approval, now }: { approval: Approval; now: number }) {
  const state = stateOf(approval, now);
  return (
    <section className="request" aria-labelledby="request-title">
      <h2 id="request-title">{approval.title}</h2>
      <ol aria-label="Dòng thời gian" className="timeline">
        <li>
          <span className="timeline__mark" data-state="approved" aria-hidden="true">
            ✓
          </span>
          <div className="timeline__head">
            <h3>Tạo yêu cầu</h3>
            <Moment at={approval.created_at} now={now} />
          </div>
          <p className="request__workflow">
            Quy trình <code>{approval.workflow_id}</code>
          </p>
        </li>
        <li>
          <span className="timeline__mark" data-state={state} aria-hidden="true">
            {MARKS[state]}
          </span>
          {/* Không ghi "Đã duyệt" ở đây: thẻ bên dưới mới biết chính người này duyệt, hay bên khác
              đã nhanh tay hơn. */}
          <div className="timeline__head">
            <h3>Quyết định</h3>
            {state !== "waiting" && <Moment at={reachedAt(approval, state)} now={now} />}
          </div>
          <ApprovalCard approval={approval} heading={null} />
        </li>
      </ol>
    </section>
  );
}

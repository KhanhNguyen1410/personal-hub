import { useEffect, useState } from "react";
import { ProblemError } from "../auth/problem";
import { Button } from "../ui/Button";
import {
  type Approval,
  type ApprovalStatus,
  type Decision,
  type DecisionChannel,
  readApproval,
  useDecide,
} from "./api";

const CHANNEL: Record<DecisionChannel, string> = { hub: "Hub", telegram: "Telegram" };
const DONE: Record<Exclude<ApprovalStatus, "pending">, string> = {
  approved: "Đã duyệt",
  rejected: "Đã từ chối",
  expired: "Đã hết hạn",
};
const TICK_MS = 1000;
const SECONDS_PER_HOUR = 3600;
const SECONDS_PER_MINUTE = 60;

function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(timer);
  }, []);
  return now;
}

function countdown(seconds: number): string {
  const h = Math.floor(seconds / SECONDS_PER_HOUR);
  const m = Math.floor((seconds % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE);
  const s = seconds % SECONDS_PER_MINUTE;
  return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function outcome(approval: Approval): string {
  if (approval.status === "pending") return DONE.expired; // past the deadline, not closed yet
  const via = approval.decided_via ? ` qua ${CHANNEL[approval.decided_via]}` : "";
  return approval.status === "expired" ? DONE.expired : `${DONE[approval.status]}${via}`;
}

/** What a 409 means for the person who pressed: someone else (or time) got there first. */
async function lostRace(error: ProblemError, id: string): Promise<string> {
  if (error.slug === "approval-expired") return DONE.expired;
  try {
    const winner = await readApproval(id);
    return winner.decided_via
      ? `Đã được xử lý qua ${CHANNEL[winner.decided_via]}`
      : outcome(winner);
  } catch {
    return "Đã được xử lý";
  }
}

function Details({ details }: { details: Record<string, unknown> }) {
  const entries = Object.entries(details);
  if (entries.length === 0) return null;
  return (
    <dl className="approval__details">
      {entries.map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ApprovalCard({ approval }: { approval: Approval }) {
  const now = useNow();
  const decide = useDecide();
  const [notice, setNotice] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const left = Math.max(0, Math.floor((Date.parse(approval.expires_at) - now) / TICK_MS));
  const open = approval.status === "pending" && left > 0 && notice === null;

  async function choose(decision: Decision) {
    setFailed(false);
    try {
      await decide.mutateAsync({ id: approval.id, decision });
    } catch (error) {
      // WATCH: 409 không phải lỗi với người bấm: bên kia (Telegram, hết hạn) đã thắng trước.
      if (error instanceof ProblemError && error.status === 409) {
        setNotice(await lostRace(error, approval.id));
      } else {
        setFailed(true);
      }
    }
  }

  return (
    <article aria-label={approval.title} className="approval" data-status={approval.status}>
      <h2>{approval.title}</h2>
      <Details details={approval.details} />
      {open ? (
        <>
          <p className="approval__countdown">Còn {countdown(left)}</p>
          <div className="approval__actions">
            {/* Khoá cả hai nút tới khi có kết quả: chặn bấm đúp (bài học P2). */}
            <Button variant="primary" disabled={decide.isPending} onClick={() => choose("approve")}>
              Duyệt
            </Button>
            <Button disabled={decide.isPending} onClick={() => choose("reject")}>
              Từ chối
            </Button>
          </div>
        </>
      ) : (
        <p className="approval__outcome">{notice ?? outcome(approval)}</p>
      )}
      {failed && <p role="alert">Không gửi được quyết định, thử lại.</p>}
    </article>
  );
}

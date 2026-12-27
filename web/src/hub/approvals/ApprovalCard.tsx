import { type ReactNode, useState } from "react";
import { ProblemError } from "../auth/problem";
import { useNow } from "../time";
import { Button } from "../ui/Button";
import {
  type Approval,
  type ApprovalStatus,
  type Decision,
  type DecisionChannel,
  readApproval,
  useDecide,
} from "./api";
import "./approvals.css";

const CHANNEL: Record<DecisionChannel, string> = { hub: "Hub", telegram: "Telegram" };
const DONE: Record<Exclude<ApprovalStatus, "pending">, string> = {
  approved: "Đã duyệt",
  rejected: "Đã từ chối",
  expired: "Đã hết hạn",
};
const TICK_MS = 1000;
const HANDLED = "Đã được xử lý";
const CONFLICT = 409;
const SECONDS_PER_HOUR = 3600;
const SECONDS_PER_MINUTE = 60;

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

function isLostRace(error: unknown): error is ProblemError {
  return error instanceof ProblemError && error.status === CONFLICT;
}

/** What a 409 means for the person who pressed: someone else (or time) got there first. */
async function lostRace(error: ProblemError, id: string): Promise<string> {
  if (error.slug === "approval-expired") return DONE.expired;
  try {
    const winner = await readApproval(id);
    return winner.decided_via ? `${HANDLED} qua ${CHANNEL[winner.decided_via]}` : outcome(winner);
  } catch {
    return HANDLED;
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

const LABELS: Record<Decision, string> = { approve: "Duyệt", reject: "Từ chối" };

interface CardProps {
  approval: Approval;
  /** A service that knows what its requests mean may say it in its own words. */
  title?: string;
  labels?: Record<Decision, string>;
  /** In place of the bare list of `details`. */
  children?: ReactNode;
  heading?: "h2" | "h3";
  /** It no longer waits, though `approval` still says so: the list it came from dropped it. */
  gone?: boolean;
}

export function ApprovalCard(props: CardProps) {
  const { approval, title = approval.title, labels = LABELS, gone = false } = props;
  const Heading = props.heading ?? "h2";
  const now = useNow();
  const decide = useDecide();
  const [notice, setNotice] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const left = Math.max(0, Math.floor((Date.parse(approval.expires_at) - now) / TICK_MS));
  // WATCH: danh sách tải lại xong trước khi kết quả tới đây. Trong lúc còn đang gửi thì chưa kết luận
  // gì, nếu không người thua thấy "Đã duyệt" như thể chính mình đã duyệt.
  const lost = isLostRace(decide.error) ? HANDLED : null;
  const elsewhere = gone && left > 0 && !decide.isPending ? `${HANDLED} ở nơi khác` : null;
  const result = notice ?? (decide.data ? outcome(decide.data) : (lost ?? elsewhere));
  const waiting = approval.status === "pending" || decide.isPending;
  const open = waiting && left > 0 && result === null;

  async function choose(decision: Decision) {
    setFailed(false);
    try {
      await decide.mutateAsync({ id: approval.id, decision });
    } catch (error) {
      // WATCH: 409 không phải lỗi với người bấm: bên kia (Telegram, hết hạn) đã thắng trước.
      if (isLostRace(error)) {
        setNotice(await lostRace(error, approval.id));
      } else {
        setFailed(true);
      }
    }
  }

  return (
    <article aria-label={title} className="approval" data-open={open}>
      <Heading>{title}</Heading>
      {props.children ?? <Details details={approval.details} />}
      {open ? (
        <>
          <p className="approval__countdown">Còn {countdown(left)}</p>
          <div className="approval__actions">
            {/* Khoá cả hai nút tới khi có kết quả: chặn bấm đúp (bài học P2). */}
            <Button variant="primary" disabled={decide.isPending} onClick={() => choose("approve")}>
              {labels.approve}
            </Button>
            <Button disabled={decide.isPending} onClick={() => choose("reject")}>
              {labels.reject}
            </Button>
          </div>
        </>
      ) : (
        <p className="approval__outcome">{result ?? outcome(approval)}</p>
      )}
      {failed && <p role="alert">Không gửi được quyết định, thử lại.</p>}
    </article>
  );
}

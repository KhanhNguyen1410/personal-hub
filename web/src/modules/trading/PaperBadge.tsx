import type { Side } from "./api";
import { SIDE_LABELS } from "./labels";

/** Beside every heading that shows positions or money: none of it is real. */
export function PaperBadge() {
  return <span className="paper-badge">Giả lập</span>;
}

export function SideText({ side }: { side: Side }) {
  return <span className={`side side--${side}`}>{SIDE_LABELS[side]}</span>;
}

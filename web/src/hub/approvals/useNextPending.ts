import { useState } from "react";
import { useNow } from "../time";
import { type Approval, useApprovals } from "./api";

export function byDeadline(a: Approval, b: Approval): number {
  return Date.parse(a.expires_at) - Date.parse(b.expires_at);
}

const ANY = () => true;

export type NextPending = ReturnType<typeof useNextPending>;

/** One request to decide on now: of those that wait and match, the one that expires first. */
export function useNextPending(matches: (approval: Approval) => boolean = ANY) {
  const pending = useApprovals("pending");
  const now = useNow();
  const open = (pending.data ?? [])
    .filter((approval) => Date.parse(approval.expires_at) > now && matches(approval))
    .sort(byDeadline);

  // WATCH: giữ nguyên thẻ đang hiện tới khi người dùng bấm sang thẻ khác. Nếu luôn vẽ `open[0]` thì
  // vừa duyệt xong, yêu cầu kế tiếp nhảy vào đúng chỗ con trỏ, và cú bấm thừa sẽ duyệt nhầm nó.
  const [shown, setShown] = useState<Approval | null>(null);
  // LEARN: setState ngay trong lúc render (có điều kiện dừng) là cách React khuyên dùng để suy state
  // từ dữ liệu mới; dùng useEffect thì trình duyệt vẽ thừa một khung hình rỗng.
  // Đổi điều kiện (sang cặp khác) thì thẻ cũ không còn thuộc về đây nữa.
  if (shown === null ? open[0] : !matches(shown)) setShown(open[0] ?? null);

  const others = open.filter((approval) => approval.id !== shown?.id);
  return {
    isLoading: pending.isPending,
    /** Nothing to show and no way to know; an old list still counts as knowing. */
    isUnknown: pending.isError && !pending.data,
    /** What is said here is from an earlier answer; the last question got none. */
    isStale: pending.isError && pending.data !== undefined,
    shown,
    others,
    /** `shown` no longer waits: decided here or elsewhere, or past its deadline. */
    settled: others.length === open.length,
    showNext: () => setShown(others[0] ?? null),
  };
}

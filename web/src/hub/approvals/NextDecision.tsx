import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useNow } from "../time";
import { Button } from "../ui/Button";
import { Section } from "../ui/Section";
import { StateMessage } from "../ui/StateMessage";
import { ApprovalCard } from "./ApprovalCard";
import { type Approval, useApprovals } from "./api";

function byDeadline(a: Approval, b: Approval): number {
  return Date.parse(a.expires_at) - Date.parse(b.expires_at);
}

/** The pending request that expires first. */
export function NextDecision() {
  const pending = useApprovals("pending");
  const now = useNow();
  const open = (pending.data ?? [])
    .filter((approval) => Date.parse(approval.expires_at) > now)
    .sort(byDeadline);

  // WATCH: giữ nguyên thẻ đang hiện tới khi người dùng bấm sang thẻ khác. Nếu luôn vẽ `open[0]` thì
  // vừa duyệt xong, yêu cầu kế tiếp nhảy vào đúng chỗ con trỏ, và cú bấm thừa sẽ duyệt nhầm nó.
  const [shown, setShown] = useState<Approval | null>(null);
  // LEARN: setState ngay trong lúc render (có điều kiện dừng) là cách React khuyên dùng để suy state
  // từ dữ liệu mới; dùng useEffect thì trình duyệt vẽ thừa một khung hình rỗng.
  if (shown === null && open[0]) setShown(open[0]);

  const others = open.filter((approval) => approval.id !== shown?.id);
  const settled = others.length === open.length;

  return (
    <Section title="Cần bạn quyết định">
      {pending.isPending && <StateMessage kind="loading">Đang tải…</StateMessage>}
      {pending.isError && !pending.data && (
        <StateMessage kind="error">Không tải được yêu cầu chờ duyệt.</StateMessage>
      )}
      {pending.data && !shown && (
        <StateMessage kind="empty">Không có gì chờ bạn quyết định.</StateMessage>
      )}
      {shown && <ApprovalCard key={shown.id} approval={shown} heading="h3" gone={settled} />}
      {shown && others.length > 0 && (
        <p className="next-decision__more">
          {settled && (
            <Button onClick={() => setShown(others[0] ?? null)}>Xem yêu cầu tiếp theo</Button>
          )}
          <Link to="/approvals">Còn {others.length} yêu cầu khác</Link>
        </p>
      )}
    </Section>
  );
}

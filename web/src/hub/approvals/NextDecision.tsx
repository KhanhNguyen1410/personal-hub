import { Link } from "@tanstack/react-router";
import { Button } from "../ui/Button";
import { Section } from "../ui/Section";
import { StateMessage } from "../ui/StateMessage";
import { ApprovalCard } from "./ApprovalCard";
import { useNextPending } from "./useNextPending";

/** The pending request that expires first. */
export function NextDecision() {
  const { isLoading, isUnknown, shown, others, settled, showNext } = useNextPending();
  return (
    <Section title="Cần bạn quyết định">
      {isLoading && <StateMessage kind="loading">Đang tải…</StateMessage>}
      {isUnknown && <StateMessage kind="error">Không tải được yêu cầu chờ duyệt.</StateMessage>}
      {!isLoading && !isUnknown && !shown && (
        <StateMessage kind="empty">Không có gì chờ bạn quyết định.</StateMessage>
      )}
      {shown && <ApprovalCard key={shown.id} approval={shown} heading="h3" gone={settled} />}
      {shown && others.length > 0 && (
        <p className="next-decision__more">
          {settled && <Button onClick={showNext}>Xem yêu cầu tiếp theo</Button>}
          <Link to="/approvals">Còn {others.length} yêu cầu khác</Link>
        </p>
      )}
    </Section>
  );
}

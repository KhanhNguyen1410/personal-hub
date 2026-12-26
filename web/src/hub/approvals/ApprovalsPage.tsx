import { ApprovalCard } from "./ApprovalCard";
import { useApprovals } from "./api";
import "./approvals.css";

export function ApprovalsPage() {
  const approvals = useApprovals();
  if (approvals.isError && !approvals.data) {
    return <p role="alert">Không tải được danh sách duyệt.</p>;
  }
  // Pending first (they need a hand), each group newest first as the API gives it.
  const items = [...(approvals.data ?? [])].sort(
    (a, b) => Number(b.status === "pending") - Number(a.status === "pending"),
  );
  return (
    <section className="approvals">
      <h1>Auto engine</h1>
      {approvals.isSuccess && items.length === 0 && <p>Không có yêu cầu nào.</p>}
      {items.map((approval) => (
        <ApprovalCard key={approval.id} approval={approval} />
      ))}
    </section>
  );
}

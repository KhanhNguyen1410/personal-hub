import { Link, useSearch } from "@tanstack/react-router";
import { useState } from "react";
import { useNow } from "../time";
import { PageHeader } from "../ui/PageHeader";
import { StaleNote } from "../ui/Stale";
import { StateMessage } from "../ui/StateMessage";
import { useApproval, useApprovals } from "./api";
import { RequestDetail } from "./RequestDetail";
import { RequestList } from "./RequestList";
import { waitingFirst } from "./state";

/** The requests, and the one that is open: the address names it, or else it is the first. */
function useRequests(wanted: string | undefined) {
  const now = useNow();
  const list = useApprovals();
  const listed = list.data ?? [];
  // WATCH: chuông và danh sách poll lệch nhịp nhau, nên yêu cầu vừa báo có thể chưa nằm trong danh
  // sách. Không thấy thì hỏi thẳng theo id trước khi kết luận là không có.
  const missing = list.isSuccess && wanted !== undefined && !listed.some((a) => a.id === wanted);
  const single = useApproval(wanted ?? "", missing);
  const items = waitingFirst(missing && single.data ? [single.data, ...listed] : listed, now);

  // WATCH: ghim yêu cầu mở mặc định. Nếu luôn mở `items[0]` thì vừa duyệt xong danh sách sắp lại, yêu
  // cầu kế nhảy vào đúng chỗ con trỏ và cú bấm thừa sẽ duyệt nhầm nó (như `useNextPending`).
  const [first, setFirst] = useState<string | null>(null);
  if (first === null && items[0]) setFirst(items[0].id);

  // WATCH: nhớ rằng liên kết đã hỏng, đừng suy lại từ query mỗi lần render. Query lỗi mà tải lại thì
  // quay về "pending", thẻ đang hiện thay thế sẽ bị gỡ giữa chừng; còn nếu lần sau tải được thì yêu cầu
  // kia nhảy vào đúng chỗ con trỏ.
  const [broken, setBroken] = useState<string | null>(null);
  if (missing && single.isFetched && !single.data && broken !== wanted) setBroken(wanted);
  if (broken !== null && broken !== wanted) setBroken(null);
  const isUnknown = wanted !== undefined && broken === wanted;

  const named = isUnknown ? undefined : items.find((approval) => approval.id === wanted);
  const looking = missing && !single.isFetched;
  const fallback = items.find((approval) => approval.id === first) ?? items[0];
  return {
    now,
    list,
    items,
    looking,
    isUnknown,
    /** Someone chose a row: if it is the one the link named, open it after all. */
    onChoose: () => setBroken(null),
    named: named !== undefined,
    open: named ?? (looking ? undefined : fallback),
  };
}

/** Everything the workflows asked, and the open one beside it. On a phone, one or the other. */
export function EnginePage() {
  const { approval: wanted } = useSearch({ from: "/shell/engine" });
  const { now, list, items, looking, isUnknown, onChoose, named, open } = useRequests(wanted);
  return (
    <>
      <PageHeader title="Auto engine" />
      {list.isPending && <StateMessage kind="loading">Đang tải…</StateMessage>}
      {list.isError && !list.data && (
        <StateMessage kind="error">Không tải được danh sách duyệt.</StateMessage>
      )}
      {list.isError && list.data && <StaleNote />}
      {isUnknown && (
        <StateMessage kind="error">
          Không mở được yêu cầu trong liên kết{open && ", đang hiện yêu cầu đầu danh sách"}.
        </StateMessage>
      )}
      {list.data && items.length === 0 && !looking && (
        <StateMessage kind="empty">Không có yêu cầu nào.</StateMessage>
      )}
      <div className="engine" data-reading={named || looking}>
        {items.length > 0 && (
          <RequestList items={items} openId={open?.id} now={now} onChoose={onChoose} />
        )}
        <div className="engine__detail">
          <Link to="/engine" className="engine__back">
            Tất cả yêu cầu
          </Link>
          {looking && <StateMessage kind="loading">Đang mở yêu cầu…</StateMessage>}
          {open && <RequestDetail key={open.id} approval={open} now={now} />}
        </div>
      </div>
    </>
  );
}

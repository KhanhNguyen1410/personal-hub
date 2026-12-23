import { useState } from "react";
import { ProblemError } from "../../hub/auth/problem";
import { useKillSwitch, useReleaseKillSwitch } from "./api";
import { when } from "./format";

const NOT_STARTED = "Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — bấm lại";
const KILL_FAILED = "Không rõ kill switch đã bật chưa. Xem trạng thái rồi bấm lại.";
const RELEASE_REFUSED: Record<string, string> = {
  "not-halted": "Kill switch đang tắt, không cần bật lại.",
  "no-snapshot-after-halt":
    "Chưa có lần đối soát nào sau lúc dừng. Đợi sync chạy (mỗi phút) rồi bấm lại.",
  "positions-still-open": "Sàn vẫn còn vị thế mở. Đóng hết rồi bấm lại.",
  "trades-still-live": "Nhật ký còn lệnh đang đặt, đang mở hoặc không rõ. Xử lý xong rồi bấm lại.",
};

function slugOf(error: Error): string {
  return error instanceof ProblemError ? error.slug : "";
}

/** What to search for in Grafana (dashboard "Một request") to see why it failed. */
function RequestId({ error }: { error: Error }) {
  if (!(error instanceof ProblemError) || !error.requestId) return null;
  return (
    <p>
      Mã yêu cầu: <code>{error.requestId}</code>
    </p>
  );
}

export function KillSwitchPanel({
  halted,
  haltedAt,
}: {
  halted: boolean;
  haltedAt: string | null;
}) {
  const [confirming, setConfirming] = useState(false);
  const kill = useKillSwitch();
  const release = useReleaseKillSwitch();

  function onConfirm() {
    setConfirming(false);
    release.reset();
    kill.mutate();
  }

  function onRelease() {
    kill.reset();
    release.mutate();
  }

  return (
    <div className={halted ? "kill-switch kill-switch--halted" : "kill-switch"}>
      {halted && (
        <p>
          <strong>Đang dừng giao dịch</strong>
          {haltedAt && ` từ ${when(haltedAt)}`}.
        </p>
      )}
      <div className="kill-switch__actions">
        <button
          type="button"
          className="danger"
          disabled={kill.isPending}
          onClick={() => setConfirming(true)}
        >
          Bật kill switch
        </button>
        {halted && (
          <button type="button" disabled={release.isPending} onClick={onRelease}>
            Bật lại giao dịch
          </button>
        )}
      </div>
      {confirming && (
        <div role="alertdialog" aria-label="Xác nhận kill switch" className="kill-switch__confirm">
          <p>Huỷ mọi lệnh chờ, đóng mọi vị thế theo giá thị trường và chặn lệnh mới?</p>
          <button type="button" className="danger" onClick={onConfirm}>
            Xác nhận dừng giao dịch
          </button>
          <button type="button" onClick={() => setConfirming(false)}>
            Huỷ
          </button>
        </div>
      )}
      {kill.isSuccess && <p role="status">Đã chặn lệnh mới, đã khởi động việc đóng vị thế.</p>}
      {kill.isError && (
        <>
          <p role="alert">
            {slugOf(kill.error) === "kill-switch-not-started" ? NOT_STARTED : KILL_FAILED}
          </p>
          <RequestId error={kill.error} />
        </>
      )}
      {release.isError && (
        <>
          <p role="alert">{RELEASE_REFUSED[slugOf(release.error)] ?? "Không bật lại được."}</p>
          <RequestId error={release.error} />
        </>
      )}
    </div>
  );
}

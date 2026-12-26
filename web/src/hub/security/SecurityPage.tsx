import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useEffect, useState } from "react";
import { holdPage } from "../auth/api";
import { ProblemError } from "../auth/problem";
import { logout } from "../auth/session";
import {
  type DeviceSetup,
  type Proof,
  useConfirmDevice,
  useMfaStatus,
  useNewRecoveryCodes,
  useStartDevice,
} from "./api";
import "./security.css";

const MESSAGES: Record<string, string> = {
  "reauthentication-failed": "Sai mật khẩu hoặc mã. Mỗi mã chỉ dùng một lần, hãy chờ mã mới.",
  "setup-code-rejected":
    "Mã không khớp với thiết bị mới. Kiểm tra giờ trên điện thoại rồi thử lại.",
  "mfa-setup-expired":
    "Quá 10 phút, hãy bắt đầu lại. Nếu vừa xác nhận xong, thử đăng nhập bằng thiết bị mới.",
};

function describe(error: unknown): string {
  if (!(error instanceof ProblemError)) return "Không kết nối được máy chủ.";
  if (error.status === 429 && error.retryAfterSeconds) {
    return `Thử sai quá nhiều lần. Thử lại sau ${error.retryAfterSeconds} giây.`;
  }
  return MESSAGES[error.slug] ?? error.message;
}

function field(form: HTMLFormElement, name: string): string {
  return String(new FormData(form).get(name));
}

interface FormProps {
  busy: boolean;
  error: unknown;
}

function ProofForm({ busy, error, onProof }: FormProps & { onProof: (proof: Proof) => void }) {
  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    onProof({ password: field(form, "password"), code: field(form, "code") });
  }
  return (
    <form className="security__form" onSubmit={onSubmit}>
      <label>
        Mật khẩu
        <input
          name="password"
          type="password"
          autoComplete="current-password"
          required
          maxLength={1024}
        />
      </label>
      <label>
        Mã hiện tại
        <input name="code" autoComplete="one-time-code" required maxLength={64} />
      </label>
      {error !== null && <p role="alert">{describe(error)}</p>}
      <button type="submit" disabled={busy}>
        Tiếp tục
      </button>
    </form>
  );
}

function SetupForm({
  setup,
  busy,
  error,
  onCode,
}: FormProps & { setup: DeviceSetup; onCode: (code: string) => void }) {
  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onCode(field(event.currentTarget, "code"));
  }
  return (
    <form className="security__form" onSubmit={onSubmit}>
      <p>
        Quét mã bằng ứng dụng xác thực trên điện thoại mới. Thiết bị cũ vẫn dùng được tới khi xác
        nhận.
      </p>
      <img className="security__qr" src={setup.qr} alt="Mã QR của thiết bị mới" />
      <p>
        Không quét được thì nhập khoá: <code>{setup.secret}</code>
      </p>
      <label>
        Mã trên thiết bị mới
        <input
          name="code"
          autoComplete="one-time-code"
          inputMode="numeric"
          required
          maxLength={64}
        />
      </label>
      {error !== null && <p role="alert">{describe(error)}</p>}
      <button type="submit" disabled={busy}>
        Xác nhận
      </button>
    </form>
  );
}

interface IssuedCodes {
  codes: string[];
  /** Changing the device ended every session, this one included. */
  sessionEnded: boolean;
}

function RecoveryCodes({ issued, onSaved }: { issued: IssuedCodes; onSaved: () => void }) {
  // WATCH: mã chỉ hiện một lần. Phiên hết hạn lúc đang chép mà bị đẩy sang trang đăng nhập là mất mã.
  useEffect(holdPage, []);
  return (
    <div>
      <p>Mỗi mã dùng được một lần. Cất ở nơi khác điện thoại; trang này không hiện lại chúng.</p>
      <ul className="security__codes">
        {issued.codes.map((code) => (
          <li key={code}>
            <code>{code}</code>
          </li>
        ))}
      </ul>
      <button type="button" onClick={onSaved}>
        {issued.sessionEnded ? "Đã lưu, đăng nhập lại" : "Đã lưu"}
      </button>
    </div>
  );
}

interface ActionProps {
  onCodes: (codes: string[]) => void;
}

function ChangeDevice({ onCodes }: ActionProps) {
  const start = useStartDevice();
  const confirm = useConfirmDevice(onCodes);
  const expired =
    confirm.error instanceof ProblemError && confirm.error.slug === "mfa-setup-expired";

  if (start.data && !expired) {
    return (
      <SetupForm
        setup={start.data}
        busy={confirm.isPending}
        error={confirm.error}
        onCode={confirm.mutate}
      />
    );
  }

  function onProof(proof: Proof) {
    confirm.reset();
    start.mutate(proof);
  }
  return (
    <ProofForm busy={start.isPending} error={start.error ?? confirm.error} onProof={onProof} />
  );
}

function RenewRecoveryCodes({ onCodes }: ActionProps) {
  const renew = useNewRecoveryCodes(onCodes);
  return <ProofForm busy={renew.isPending} error={renew.error} onProof={renew.mutate} />;
}

type Action = "device" | "recovery";

export function SecurityPage() {
  const navigate = useNavigate();
  const status = useMfaStatus();
  const [action, setAction] = useState<Action | null>(null);
  const [issued, setIssued] = useState<IssuedCodes | null>(null);

  async function onSaved() {
    if (issued?.sessionEnded) {
      await logout();
      await navigate({ to: "/login" });
      return;
    }
    setIssued(null);
    setAction(null);
  }

  // Before anything about `status`: a failed reload of it must not take the codes away.
  if (issued) {
    return (
      <section>
        <h1>Bảo mật</h1>
        <RecoveryCodes issued={issued} onSaved={onSaved} />
      </section>
    );
  }
  if (status.isPending) return <p>Đang tải…</p>;
  if (!status.data) return <p role="alert">{describe(status.error)}</p>;
  if (!status.data.enabled) {
    return (
      <section>
        <h1>Bảo mật</h1>
        <p>Chưa bật xác thực hai lớp.</p>
        <p>
          Bật bằng lệnh <code>make enroll-mfa user=&lt;tên&gt;</code> trên máy chủ. Không bật được ở
          đây, để người lộ được mật khẩu không tự gắn điện thoại của họ.
        </p>
      </section>
    );
  }
  return (
    <section>
      <h1>Bảo mật</h1>
      <p>
        Xác thực hai lớp đang bật. Còn {status.data.recovery_codes_left} mã khôi phục chưa dùng.
      </p>
      <div className="security__actions">
        <button type="button" onClick={() => setAction("device")}>
          Đổi thiết bị
        </button>
        <button type="button" onClick={() => setAction("recovery")}>
          Tạo lại mã khôi phục
        </button>
      </div>
      {action === "device" && (
        <ChangeDevice onCodes={(codes) => setIssued({ codes, sessionEnded: true })} />
      )}
      {action === "recovery" && (
        <RenewRecoveryCodes onCodes={(codes) => setIssued({ codes, sessionEnded: false })} />
      )}
    </section>
  );
}

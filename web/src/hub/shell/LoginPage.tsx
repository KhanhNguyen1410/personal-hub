import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ProblemError } from "../auth/problem";
import { login } from "../auth/session";
import { Button } from "../ui/Button";
import { Logo } from "../ui/Logo";
import hero from "./hero.webp";
import "./login.css";

const MFA_REQUIRED = "mfa-required";
const MESSAGES: Record<string, string> = {
  "invalid-mfa-code": "Mã sai hoặc đã dùng. Chờ mã mới rồi thử lại.",
  "mfa-enrollment-required":
    "Tài khoản chưa có xác thực hai lớp. Chạy `make enroll-mfa` trên máy chủ rồi đăng nhập lại.",
};

function describe(error: unknown): string {
  if (error instanceof ProblemError) {
    if (error.status === 429 && error.retryAfterSeconds) {
      return `Thử sai quá nhiều lần. Thử lại sau ${error.retryAfterSeconds} giây.`;
    }
    return MESSAGES[error.slug] ?? error.message;
  }
  return "Không kết nối được máy chủ.";
}

export function LoginPage() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [askCode, setAskCode] = useState(false);
  const codeInput = useRef<HTMLInputElement>(null);

  // LEARN: ô nhập mã chỉ có trong DOM sau lần render kế tiếp, nên focus trong effect, không focus
  // ngay sau setAskCode.
  useEffect(() => {
    if (askCode) codeInput.current?.focus();
  }, [askCode]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const code = form.get("code");
      await login(
        String(form.get("username")),
        String(form.get("password")),
        code ? String(code) : undefined,
      );
      await navigate({ to: "/" });
    } catch (caught) {
      if (caught instanceof ProblemError && caught.slug === MFA_REQUIRED) {
        setAskCode(true);
      } else {
        setError(describe(caught));
        // Mã nào cũng chỉ gửi được một lần, để lại trong ô thì lần bấm sau chắc chắn sai.
        if (codeInput.current) codeInput.current.value = "";
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <main className="login__main">
        <p className="login__brand">
          <Logo />
          Personal Hub
        </p>
        <form className="login__form" onSubmit={onSubmit}>
          <h1>Vào căn cứ</h1>
          <label>
            Tên đăng nhập
            <input name="username" autoComplete="username" required maxLength={128} />
          </label>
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
          {askCode && (
            <label>
              Mã xác thực (hoặc mã khôi phục)
              <input
                ref={codeInput}
                name="code"
                autoComplete="one-time-code"
                required
                maxLength={64}
              />
            </label>
          )}
          {error && <p role="alert">{error}</p>}
          <Button type="submit" variant="primary" disabled={busy}>
            Đăng nhập
          </Button>
        </form>
        <p className="login__guest">
          {/* `<a>`, không phải `<Link>`: trang giới thiệu là app khác, nằm ngoài /hub. */}
          Hub này chỉ có một tài khoản. Bạn là khách? <a href="/">Xem trang giới thiệu</a>
        </p>
      </main>
      <div className="login__art">
        <img src={hero} alt="" width="900" height="900" />
      </div>
    </div>
  );
}

import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { ProblemError } from "../auth/problem";
import { login } from "../auth/session";

function describe(error: unknown): string {
  if (error instanceof ProblemError) {
    if (error.status === 429 && error.retryAfterSeconds) {
      return `Thử sai quá nhiều lần. Thử lại sau ${error.retryAfterSeconds} giây.`;
    }
    return error.message;
  }
  return "Không kết nối được máy chủ.";
}

export function LoginPage() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await login(String(form.get("username")), String(form.get("password")));
      await navigate({ to: "/" });
    } catch (caught) {
      setError(describe(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>Personal Hub</h1>
      <form onSubmit={onSubmit}>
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
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={busy}>
          Đăng nhập
        </button>
      </form>
    </main>
  );
}

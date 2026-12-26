import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { beforeEach, expect, test, vi } from "vitest";
import { apiFetch, setSessionLostHandler } from "../src/hub/auth/api";
import { CORE, renderAt, serve } from "./helpers";
import { server } from "./setup";

const MFA = "*/api/core/v1/auth/2fa";
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];

const refusal = (status: number, slug: string, detail: string) =>
  HttpResponse.json({ type: `urn:hub:problem:${slug}`, title: "t", status, detail }, { status });

function mfaStatus(values: object = {}) {
  server.use(
    http.get(MFA, () =>
      HttpResponse.json({
        enabled: true,
        required: true,
        confirmed_at: "2026-12-23T09:00:00Z",
        recovery_codes_left: 7,
        ...values,
      }),
    ),
  );
}

beforeEach(() => {
  serve([CORE]);
});

async function prove(user: ReturnType<typeof userEvent.setup>, button: string) {
  await user.click(await screen.findByRole("button", { name: button }));
  await user.type(screen.getByLabelText("Mật khẩu"), "secret-password");
  await user.type(screen.getByLabelText("Mã hiện tại"), "123456");
  await user.click(screen.getByRole("button", { name: "Tiếp tục" }));
}

test("the menu links to the security page", async () => {
  mfaStatus();
  renderAt("/hub/core");

  const foot = await screen.findByRole("group", { name: "Tài khoản" });

  expect(within(foot).getByRole("link", { name: "Bảo mật" })).toHaveAttribute(
    "href",
    "/hub/security",
  );
});

test("shows how many recovery codes are left", async () => {
  mfaStatus();
  renderAt("/hub/security");

  expect(await screen.findByText(/Còn 7 mã khôi phục/)).toBeInTheDocument();
});

test("without a device it points to the server, and offers no button", async () => {
  mfaStatus({ enabled: false, required: false, confirmed_at: null, recovery_codes_left: 0 });
  renderAt("/hub/security");

  expect(await screen.findByText(/enroll-mfa/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Đổi thiết bị" })).not.toBeInTheDocument();
});

test("new recovery codes are shown after password and code", async () => {
  let sent: unknown;
  mfaStatus();
  server.use(
    http.post(`${MFA}/recovery-codes`, async ({ request }) => {
      sent = await request.json();
      return HttpResponse.json({ recovery_codes: CODES });
    }),
  );
  renderAt("/hub/security");

  await prove(userEvent.setup(), "Tạo lại mã khôi phục");

  expect(await screen.findByText(CODES[0] as string)).toBeInTheDocument();
  expect(sent).toEqual({ password: "secret-password", code: "123456" });
});

test("a refused proof is sent once and explained", async () => {
  let calls = 0;
  mfaStatus();
  server.use(
    http.post(`${MFA}/recovery-codes`, () => {
      calls += 1;
      return refusal(403, "reauthentication-failed", "Wrong password or code");
    }),
  );
  renderAt("/hub/security");

  await prove(userEvent.setup(), "Tạo lại mã khôi phục");

  expect(await screen.findByRole("alert")).toHaveTextContent("Sai mật khẩu hoặc mã");
  expect(calls).toBe(1);
});

test("changing the device shows a QR code, then the codes, then asks to log in again", async () => {
  mfaStatus();
  server.use(
    http.post(`${MFA}/device`, () =>
      HttpResponse.json({ secret: "SAMPLE-SETUP-KEY", qr: "data:image/svg+xml,x" }),
    ),
    http.post(`${MFA}/device/confirm`, () => HttpResponse.json({ recovery_codes: CODES })),
    http.post("*/api/core/v1/auth/logout", () => new HttpResponse(null, { status: 204 })),
  );
  const router = renderAt("/hub/security");
  const user = userEvent.setup();

  await prove(user, "Đổi thiết bị");
  expect(await screen.findByRole("img", { name: /QR/ })).toHaveAttribute(
    "src",
    "data:image/svg+xml,x",
  );
  expect(screen.getByText("SAMPLE-SETUP-KEY")).toBeInTheDocument();
  await user.type(screen.getByLabelText("Mã trên thiết bị mới"), "654321");
  await user.click(screen.getByRole("button", { name: "Xác nhận" }));

  expect(await screen.findByText(CODES[1] as string)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Đã lưu, đăng nhập lại" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
});

test("a wrong code of the new device keeps the QR code on screen", async () => {
  mfaStatus();
  server.use(
    http.post(`${MFA}/device`, () =>
      HttpResponse.json({ secret: "SAMPLE-SETUP-KEY", qr: "data:image/svg+xml,x" }),
    ),
    http.post(`${MFA}/device/confirm`, () =>
      refusal(422, "setup-code-rejected", "The code does not match the new device"),
    ),
  );
  renderAt("/hub/security");
  const user = userEvent.setup();

  await prove(user, "Đổi thiết bị");
  await user.type(await screen.findByLabelText("Mã trên thiết bị mới"), "000000");
  await user.click(screen.getByRole("button", { name: "Xác nhận" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Mã không khớp");
  expect(screen.getByRole("img", { name: /QR/ })).toBeInTheDocument();
});

test("an expired setup goes back to the password form, and can be started again", async () => {
  mfaStatus();
  server.use(
    http.post(`${MFA}/device`, () =>
      HttpResponse.json({ secret: "SAMPLE-SETUP-KEY", qr: "data:image/svg+xml,x" }),
    ),
    http.post(`${MFA}/device/confirm`, () => refusal(409, "mfa-setup-expired", "expired")),
  );
  renderAt("/hub/security");
  const user = userEvent.setup();
  await prove(user, "Đổi thiết bị");
  await user.type(await screen.findByLabelText("Mã trên thiết bị mới"), "654321");

  await user.click(screen.getByRole("button", { name: "Xác nhận" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Quá 10 phút");
  expect(screen.queryByRole("img", { name: /QR/ })).not.toBeInTheDocument();
  await prove(user, "Đổi thiết bị");
  expect(await screen.findByRole("img", { name: /QR/ })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("recovery codes stay on screen whatever the reloaded status says", async () => {
  mfaStatus();
  server.use(
    http.post(`${MFA}/recovery-codes`, () => {
      mfaStatus({ enabled: false, confirmed_at: null, recovery_codes_left: 0 });
      return HttpResponse.json({ recovery_codes: CODES });
    }),
  );
  renderAt("/hub/security");

  await prove(userEvent.setup(), "Tạo lại mã khôi phục");

  expect(await screen.findByText(CODES[0] as string)).toBeInTheDocument();
  await new Promise((resolve) => setTimeout(resolve, 100)); // the reload lands
  expect(screen.getByText(CODES[0] as string)).toBeInTheDocument();
});

test("losing the session does not leave the page while recovery codes are shown", async () => {
  // Changing the device ends every session, this one too: the next poll of the shell gets a 401.
  const lost = vi.fn();
  setSessionLostHandler(lost);
  mfaStatus();
  server.use(
    http.post(`${MFA}/recovery-codes`, () => HttpResponse.json({ recovery_codes: CODES })),
  );
  renderAt("/hub/security");
  const user = userEvent.setup();
  await prove(user, "Tạo lại mã khôi phục");
  await screen.findByText(CODES[0] as string);
  server.use(
    http.get("*/api/core/v1/me", () => refusal(401, "unauthorized", "expired")),
    http.post("*/api/core/v1/auth/refresh", () => refusal(401, "session-expired", "expired")),
  );

  await expect(apiFetch("/api/core/v1/me")).rejects.toThrow();
  expect(lost).not.toHaveBeenCalled();

  await user.click(screen.getByRole("button", { name: "Đã lưu" }));
  await expect(apiFetch("/api/core/v1/me")).rejects.toThrow();
  expect(lost).toHaveBeenCalled();
});

test("losing the session while the server prepares the codes does not lose them", async () => {
  const lost = vi.fn();
  setSessionLostHandler(lost);
  mfaStatus();
  server.use(
    http.post(`${MFA}/recovery-codes`, async () => {
      server.use(
        http.get("*/api/core/v1/me", () => refusal(401, "unauthorized", "expired")),
        http.post("*/api/core/v1/auth/refresh", () => refusal(401, "session-expired", "expired")),
      );
      await expect(apiFetch("/api/core/v1/me")).rejects.toThrow();
      return HttpResponse.json({ recovery_codes: CODES });
    }),
  );
  renderAt("/hub/security");

  await prove(userEvent.setup(), "Tạo lại mã khôi phục");

  expect(await screen.findByText(CODES[0] as string)).toBeInTheDocument();
  expect(lost).not.toHaveBeenCalled();
});

test("logs out everywhere, also when the 2FA status cannot be read", async () => {
  let called = false;
  server.use(
    http.get(MFA, () => refusal(500, "boom", "x")),
    http.post("*/api/core/v1/auth/logout-all", () => {
      called = true;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const router = renderAt("/hub/security");

  await userEvent
    .setup()
    .click(await screen.findByRole("button", { name: "Đăng xuất mọi thiết bị" }));

  await screen.findByRole("button", { name: "Đăng nhập" });
  expect(called).toBe(true);
  expect(router.state.location.pathname).toBe("/login");
});

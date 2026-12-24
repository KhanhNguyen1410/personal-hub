import { problemFrom } from "./problem";
import { newRequestId, REQUEST_ID_HEADER } from "./requestId";

const AUTH = "/api/core/v1/auth";
const LOCK_NAME = "hub-refresh";
const CHANNEL_NAME = "hub-session";
const RATE_LIMITED = 429;
const MAX_REFRESH_TRIES = 3;
const DEFAULT_WAIT_SECONDS = 1;
const MAX_WAIT_SECONDS = 5;
const MS_PER_SECOND = 1000;

// LEARN: access token chỉ nằm trong biến module (bộ nhớ), không bao giờ ở localStorage hay
// sessionStorage: XSS đọc được hai nơi đó. Mất khi reload là chủ ý; cookie refresh HttpOnly
// (JS không đọc được) đưa phiên trở lại qua `restoreSession()`.
let accessToken: string | null = null;
// Tăng mỗi khi token đổi; để biết "có ai refresh trong lúc mình chờ lock không".
let tokenGeneration = 0;
let inflight: Promise<boolean> | null = null;

const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CHANNEL_NAME);

type Message = { type: "token"; token: string } | { type: "logout" };

function setToken(token: string | null, { broadcast }: { broadcast: boolean }): void {
  accessToken = token;
  tokenGeneration += 1;
  if (broadcast && channel) {
    channel.postMessage(token ? { type: "token", token } : { type: "logout" });
  }
}

// Tab khác refresh xong thì dùng luôn token đó, không gọi API (cookie đã xoay rồi).
if (channel) {
  channel.onmessage = (event: MessageEvent<Message>) => {
    setToken(event.data.type === "token" ? event.data.token : null, { broadcast: false });
  };
}

export function getAccessToken(): string | null {
  return accessToken;
}

async function postAuth(path: string, body?: unknown, token?: string): Promise<Response> {
  const headers: Record<string, string> = { [REQUEST_ID_HEADER]: newRequestId() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(`${AUTH}/${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/** Throws ProblemError `mfa-required` when the password is right but a code is needed. */
export async function login(username: string, password: string, code?: string): Promise<void> {
  // JSON.stringify drops `code` when it is undefined.
  const response = await postAuth("login", { username, password, code });
  if (!response.ok) throw await problemFrom(response);
  setToken(((await response.json()) as { access_token: string }).access_token, { broadcast: true });
}

export async function logout(): Promise<void> {
  try {
    await postAuth("logout");
  } finally {
    // Dù mạng lỗi, phía client vẫn phải quên token.
    setToken(null, { broadcast: true });
  }
}

export async function logoutAll(): Promise<void> {
  const response = await postAuth("logout-all", undefined, accessToken ?? undefined);
  if (!response.ok) throw await problemFrom(response);
  setToken(null, { broadcast: true });
}

async function withCrossTabLock<T>(work: () => Promise<T>): Promise<T> {
  // WATCH: Web Locks chỉ có trong secure context (HTTPS hoặc localhost); không có thì chạy thẳng.
  if (typeof navigator === "undefined" || !navigator.locks) return work();
  return navigator.locks.request(LOCK_NAME, work);
}

// LEARN: 429 từ gateway nghĩa là "chưa xử lý", cookie refresh chưa bị xoay nên gọi lại với chính nó
// là an toàn. Coi 429 là "mất phiên" thì đăng xuất người dùng chỉ vì nhiều tab reload cùng lúc.
// WATCH: chỉ thử lại với 429; 401 và các lỗi khác vẫn là mất phiên thật.
async function refreshRequest(): Promise<Response> {
  let response = await postAuth("refresh");
  for (
    let attempt = 1;
    attempt < MAX_REFRESH_TRIES && response.status === RATE_LIMITED;
    attempt++
  ) {
    const asked = Number(response.headers.get("Retry-After"));
    const seconds = Math.min(asked > 0 ? asked : DEFAULT_WAIT_SECONDS, MAX_WAIT_SECONDS);
    await new Promise((resolve) => setTimeout(resolve, seconds * MS_PER_SECOND));
    response = await postAuth("refresh");
  }
  return response;
}

async function doRefresh(): Promise<boolean> {
  const generationBefore = tokenGeneration;
  return withCrossTabLock(async () => {
    // Trong lúc chờ lock, tab khác có thể đã refresh (và báo qua BroadcastChannel).
    // Gọi lại với cookie cũ sẽ bị server coi là "dùng lại" và huỷ cả phiên.
    if (tokenGeneration !== generationBefore) return accessToken !== null;
    const response = await refreshRequest();
    if (!response.ok) {
      setToken(null, { broadcast: false });
      return false;
    }
    setToken(((await response.json()) as { access_token: string }).access_token, {
      broadcast: true,
    });
    return true;
  });
}

// Single-flight trong một tab: mọi lời gọi cùng lúc dùng chung một Promise.
export function refresh(): Promise<boolean> {
  inflight ??= doRefresh().finally(() => {
    inflight = null;
  });
  return inflight;
}

export function restoreSession(): Promise<boolean> {
  return refresh();
}

/** Test only: forget everything between tests. */
export function resetSessionForTests(): void {
  accessToken = null;
  tokenGeneration = 0;
  inflight = null;
}

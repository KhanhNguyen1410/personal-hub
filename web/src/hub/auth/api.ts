import { problemFrom } from "./problem";
import { newRequestId, REQUEST_ID_HEADER } from "./requestId";
import { getAccessToken, refresh } from "./session";

let onSessionLost: () => void = () => {
  window.location.assign("/hub/login");
};

/** The router sets this so losing the session navigates inside the SPA instead of reloading. */
export function setSessionLostHandler(handler: () => void): void {
  onSessionLost = handler;
}

let holds = 0;

/**
 * Keep the page where it is even if the session is lost, for something shown only once. Requests
 * still fail; the first one refused after `release` leaves the page as usual.
 */
export function holdPage(): () => void {
  holds += 1;
  return () => {
    holds -= 1;
  };
}

// A request without an answer would keep its button locked for ever.
const TIMEOUT_MS = 30_000;

function send(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  headers.set(REQUEST_ID_HEADER, newRequestId());
  // Mỗi lượt gửi một hạn mới: lượt thử lại sau khi refresh không bị trừ vào giờ của lượt trước.
  const signal = init.signal ?? AbortSignal.timeout(TIMEOUT_MS);
  return fetch(path, { ...init, headers, signal, credentials: "same-origin" });
}

/** fetch with the bearer token; on 401 refreshes once and retries. Throws ProblemError on errors. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const tokenUsed = getAccessToken();
  let response = await send(path, init, tokenUsed);
  if (response.status === 401) {
    // Hai request cùng 401: request đến sau thấy token đã đổi thì chỉ thử lại, không refresh nữa.
    const alreadyRefreshed = getAccessToken() !== tokenUsed && getAccessToken() !== null;
    if (!alreadyRefreshed && !(await refresh())) {
      if (holds === 0) onSessionLost();
      throw await problemFrom(response);
    }
    response = await send(path, init, getAccessToken());
  }
  if (!response.ok) throw await problemFrom(response);
  return response;
}

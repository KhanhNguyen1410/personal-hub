import { REQUEST_ID_HEADER } from "./requestId";

// RFC 9457 problem+json do mọi service trả (hub_common.web).
export interface Problem {
  type: string;
  title: string;
  status: number;
  detail: string;
  request_id?: string | null;
}

export class ProblemError extends Error {
  readonly status: number;
  readonly slug: string;
  readonly retryAfterSeconds: number | null;
  readonly requestId: string | null;

  constructor(problem: Problem, retryAfterSeconds: number | null = null) {
    super(typeof problem.detail === "string" ? problem.detail : problem.title);
    this.name = "ProblemError";
    this.status = problem.status;
    this.slug = problem.type.replace("urn:hub:problem:", "");
    this.retryAfterSeconds = retryAfterSeconds;
    this.requestId = problem.request_id ?? null;
  }
}

export async function problemFrom(response: Response): Promise<ProblemError> {
  const retry = Number(response.headers.get("Retry-After"));
  const retryAfter = Number.isFinite(retry) && retry > 0 ? retry : null;
  const sentId = response.headers.get(REQUEST_ID_HEADER);
  try {
    const problem = (await response.json()) as Problem;
    return new ProblemError({ ...problem, request_id: problem.request_id ?? sentId }, retryAfter);
  } catch {
    // Không phải problem+json (vd. lỗi từ proxy): vẫn trả một lỗi có status đúng.
    const fallback = { type: "urn:hub:problem:unknown", title: "Error", status: response.status };
    const problem = { ...fallback, detail: response.statusText, request_id: sentId };
    return new ProblemError(problem, retryAfter);
  }
}

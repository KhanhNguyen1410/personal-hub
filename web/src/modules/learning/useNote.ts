import { useQuery } from "@tanstack/react-query";
import { ProblemError } from "../../hub/auth/problem";
import { getNote } from "./api";
import { errorText, noteKey } from "./board";

/** The reader and the editor share this: opening the editor shows at once what was being read. */
export function useNote(id: string | null) {
  return useQuery({
    queryKey: noteKey(id ?? ""),
    queryFn: () => getNote(id as string),
    enabled: id !== null,
  });
}

export function isNotFound(error: unknown): boolean {
  return error instanceof ProblemError && error.status === 404;
}

export function noteErrorText(error: unknown): string {
  return isNotFound(error)
    ? "Không tìm thấy ghi chú."
    : errorText(error, "Không tải được ghi chú.");
}

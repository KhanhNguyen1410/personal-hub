import { StateMessage } from "./StateMessage";

// LEARN: React Query giữ dữ liệu cũ khi lượt tải lại bị lỗi (`isError` và `data` cùng có). Dữ liệu cũ
// vẫn có ích, nhưng phải nói là cũ, nếu không trang khẳng định điều nó không còn biết.
/** The page still shows what it had, but could not ask again. */
export function StaleNote() {
  return <StateMessage kind="error">Không cập nhật được, có thể đã cũ.</StateMessage>;
}

/** The same, for a number in a line of text. */
export function markStale(text: string, isStale: boolean): string {
  return isStale ? `${text}, có thể đã cũ` : text;
}

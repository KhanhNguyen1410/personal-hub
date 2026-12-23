export const REQUEST_ID_HEADER = "X-Request-Id";

// LEARN: id do phía gọi tạo ra thì log của mọi service (và trace) của đúng lần gửi đó tìm được bằng
// một chuỗi, kể cả khi trình duyệt không nhận được câu trả lời. Mỗi lần gửi một id mới: lần thử lại
// là một request khác, trộn chung thì không biết dòng log nào của lần nào.
// WATCH: `crypto.randomUUID` chỉ có trong secure context (HTTPS hoặc localhost).
export function newRequestId(): string {
  return crypto.randomUUID();
}

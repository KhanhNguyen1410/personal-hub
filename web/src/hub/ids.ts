const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/**
 * Whether this may be the id of something the services store.
 * WATCH: id lấy từ URL là chữ người khác gõ được. Ghép thẳng vào đường dẫn API thì `../tasks/<id>` trỏ
 * sang một tài nguyên khác, nên kiểm trước khi ghép.
 */
export function isUuid(id: string): boolean {
  return UUID.test(id);
}

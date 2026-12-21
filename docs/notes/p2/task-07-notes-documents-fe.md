# P2 Task 7: FE note và tài liệu

## Quyết định
- **Một `NotePage` cho cả note mới và note cũ**: route `/learning/notes/new` và `/learning/notes/$noteId` dùng chung, `key={noteId ?? "new"}`
  để đổi note là dựng form mới. Soạn note mới chưa gọi API; `Lưu` mới `POST`, rồi `navigate(..., { replace: true })` sang id vừa tạo.
- **`Editor` chỉ mount sau khi note đã tải**, nên bản nháp được điền đúng một lần (đơn giản hơn `useEffect` của `TaskPage`) và tải lại nền
  không ghi đè chữ đang gõ. 409 giữ nguyên bản nháp, nút "Xem bản mới" mới thay nội dung.
- **"Chưa lưu" = bản nháp khác bản đã lưu** (`saved`), không phải "đã gõ gì đó": gõ rồi xoá về như cũ thì rời trang không hỏi.
- **Chặn rời trang**: `useBlocker({ shouldBlockFn, enableBeforeUnload })` đọc hai `ref` lúc được gọi (xem `# WATCH:` trong `NotePage.tsx`). Hỏi bằng `window.confirm`.
- **Markdown**: `react-markdown` + `remark-gfm`, không `rehype-raw`; thẻ `<a>` luôn `target="_blank" rel="noreferrer"`.
- **Tải về**: `downloadDocument` lấy blob qua `apiFetch`; tên lấy từ `Document.name`. `Content-Disposition` có `filename="document"` cho client cũ và `filename*=UTF-8''<tên>` cho client hiểu RFC 6266; FE không dựa vào header vì phải gắn Authorization.
- **Đổi tên/xoá tài liệu** dùng `window.prompt` / `window.confirm` như xoá task ở Task 6; mọi lỗi vào một `role="alert"` qua hàm `attempt`.
- **Nút trong bảng có `aria-label` đủ tên file** ("Tải về bao-cao.pdf") để người đọc màn hình và test phân biệt được các dòng.

## Chỗ dễ sai (đã gặp)
- `router.navigate` bị `useBlocker` chặn thì promise **không bao giờ resolve**. Test `await` nó sẽ treo đến timeout 5 s, và các test sau
  trong file render ra `<div />` rỗng (trông như lỗi khác). Dùng `void router.navigate(...)` rồi `waitFor`.
- Lưu note mới rồi `navigate` ngay: blocker vẫn thấy "chưa lưu" vì chưa render lại. Phải tắt `guard` (ref) trước khi `navigate`.
- Vitest không đọc được byte của `File` jsdom khi dùng làm body `fetch` (`Vitest cannot read the bytes of a jsdom Blob`). Test dùng `File` của `node:buffer`.
- `userEvent.type` hiểu `[` và `{` là phím đặc biệt: gõ markdown bằng `user.paste`.
- `make format` chỉ chạy ruff; web dùng `npx biome check --write .` trong `web/`.

## Giới hạn
- Trang note chưa có tự lưu nháp vào `localStorage`; đóng tab là mất (có `beforeunload` cảnh báo).
- Bundle JS chính 605 KB thô / 188 KB gzip; Vite cảnh báo chunk > 500 KB. Nếu thêm trang nặng nữa thì tách bằng `lazyRouteComponent`
  (`react-markdown` là phần lớn của mức tăng).
- Danh sách tài liệu/ghi chú sau khi xoá có thể hiện bản cache cũ vài chục ms trước khi refetch xong.
- Thử đỏ test HTML độc bằng `rehype-raw`: chưa thử (không có trong lockfile, plan cấm cài chỉ để thử). Chromium thật xác nhận không có `<img>`.
- Chưa có e2e Playwright cho note/tài liệu (thuộc Task 8).

## Đỏ trước, xanh sau
- `npm run test -w web`: 17 test đỏ trên 70: `Unable to find a label with the text of: Chọn tệp`, `... Nội dung`, `Unable to find role="link" and name "Trang một"`,
  `Unable to find role="button" and name "Tải về Báo cáo.pdf"`. Sau khi code: 70 passed.
- Review P2: Lưu ghi chú mới có guard `saving` (ref) chống bấm đúp; `onShowLatest` bắt lỗi; tải file gắn link vào DOM và thu hồi URL sau 1 s. Nit chưa sửa: `max_length` ở body ghi chú, handle `open` khi client ngắt sớm, file mồ côi khi cancel đúng lúc `os.replace`.

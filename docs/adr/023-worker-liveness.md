# ADR-023: Phát hiện worker chết bằng poller của Temporal; `hub-watch` canh từ host

- Trạng thái: chấp nhận (2026-12-28, P7 Task 0)

## Bối cảnh

Worker không có cổng HTTP để hỏi. P7 phải phát hiện một worker chết trong 5 phút, và không được restart nhầm worker đang khoẻ.

## Quyết định

- `ops-worker` hỏi Temporal mỗi 60 giây: task queue của worker được poll lần cuối lúc nào.
- Quá **120 giây** không poll là một lần hỏng. **Hai lần hỏng liên tiếp** mới là chết. Tệ nhất khoảng 4 phút.
- Temporal không trả lời là "không biết", **không phải** "mọi worker đều chết".
- `hub-watch`, một systemd timer trên host, canh những thứ `ops` không tự canh được (Temporal, `ops-worker`, Postgres, `core`,
  Docker) và gửi thẳng Bot API.

## Hệ quả

- Không cần Docker, và bắt được cả worker còn sống mà không nhận việc.
- Số đo ngày 26/12/2026: worker rảnh có lần poll cũ nhất 52 giây; sau SIGKILL, poller cũ còn hiện tới 182–302 giây. Vì vậy
  không thể chỉ dựa vào "danh sách poller rỗng".
- Ngoại lệ của ADR-018: staging không có Alertmanager, nên `hub-watch` không đi qua nó.
- Cả VPS chết thì không ai báo; để P8, như ADR-018.

## Phương án đã loại

- **Hỏi trạng thái container:** cần Docker socket, và không thấy worker treo.
- **Worker tự ghi nhịp vào DB:** thêm code ở mọi worker; Postgres chậm thì mọi worker trông như chết.
- **Restart ngay lần hỏng đầu:** mỗi lần deploy đều có lúc vắng worker vài giây.

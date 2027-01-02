# Task 7: `hub-watch`, canh từ host

- **Đã làm:** `hub_watch.py` chạy bằng systemd timer 2 phút, hỏi Docker trạng thái mọi container và hỏi Postgres lần kiểm cuối của `ops-worker`.
  Hỏng ba lần liên tiếp thì nhắn điện thoại một lần, hết hỏng nhắn một lần. Nó không sửa gì.
- **Vì sao:** `ops` không tự canh được mình, Temporal, Postgres hay Docker. Tin gửi thẳng Bot API, không qua thứ nào đang được canh.
- **Kiểm:** `make test s=hub_tools`, `make ansible-check`; `test_watch.py` chạy script với Docker và Postgres thật.

## Khi nào bỏ lượt (giữ nguyên bộ đếm)

Khoá deploy đang bị giữ (deploy, rollback, restart), đang bảo trì, hoặc máy chưa cài bản nào.

## Dễ sai

- **"Không biết" không phải "đã khoẻ".** Docker chết thì sự cố cũ vẫn giữ nguyên, không nhắn `✅`.
- **Gửi lỗi thì chưa được ghi là đã báo.** Lần sau gửi lại; unit thoát 1 để thấy trong `systemctl`.
- **Unit không được `Requires=docker.service`:** Docker chết thì systemd sẽ không chạy luôn cả người canh. Có test giữ.
- **Thêm bản phát hành không còn `core`, `gateway`, `postgres` hay `temporal`** thì phải sửa `ALWAYS`.
- **Tin chỉ chứa câu cố định.** Output của lệnh có thể có bí mật, chỉ vào journal.
- **Đổi `HEARTBEAT_SECONDS`:** phải dài hơn nhiều chu kỳ 60 giây của `ops.health-check`.

## Chưa bắt được

- **Đĩa đầy:** không ghi được `watch.json` thì không đếm được tới ba, nên không có tin. Chỉ thấy trong journal (unit thoát 1).
- **File `state.json` hay cờ bảo trì không đọc được:** lượt kiểm dừng với mã 1, không nhắn.
- **Worker chết rồi được Docker bật lại liên tục** mà đúng lúc nhìn lại đang `running`: bộ đếm về 0. Thường không lọt ba lần liên tiếp vì Docker giãn dần lần bật.
- **Cả VPS chết:** không ai báo, để P8 (Q7).

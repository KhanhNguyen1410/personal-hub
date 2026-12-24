# Task 7: backup và khôi phục

Cách dùng, cách cài và mọi lỗi thường gặp: `docs/runbooks/restore.md`.

## Đã đo (24/12/2026, máy dev WSL)
- Ba database cộng lại 769 MB (4 triệu dòng) và 400 tài liệu 1 MB: backup 24 giây, file 501 MB, `make restore-drill` **32 giây**
  (mục tiêu dưới 2 giờ). VPS chậm hơn và có đường mạng: đo lại ở Task 9.

## Lưu ý
- `hub_backup.py` chạy bằng Python của Ubuntu (3.12), không phải 3.15 của repo. `ruff` kiểm riêng thư mục đó theo `py312`; mypy vẫn kiểm
  theo 3.15, nên test chạy script thật trong container `python:3.12-slim`.
- Lệnh trên máy dev import script qua `PYTHONPATH=deploy/host` (đặt trong Makefile, pytest và mypy). Chạy `python -m hub_tools.restore` tay thì phải tự đặt.
- Số dòng đếm trong **cùng snapshot** với `pg_dump`, nên so bằng tuyệt đối được dù service đang ghi.
- `verify` chỉ so checksum, không cần khoá. Nó bắt file hỏng, không bắt người cố ý thay backup: ai có khoá công khai cũng tạo được file hợp lệ.
- Xoá tài liệu đúng trong vài giây giữa dump và chép file thì backup đó có dòng không file, drill sẽ đỏ. Upload thì không bị.
- `make restore` không xoá file có sẵn trong volume, chỉ ghi thêm; file thừa thành mồ côi, `make orphan-files` thấy.
- Ba database khôi phục lần lượt, không nguyên tử. Hỏng giữa chừng thì chạy lại.
- Xoá bản cũ thất bại chỉ in cảnh báo, exit vẫn 0: backup mới đã tốt và deploy đang chờ nó.
- Bản kéo về nằm ở `~/personal-hub-backups`, ngoài repo.

## Chưa kiểm
- VPS, máy ảo, systemd chạy thật (mới `systemd-analyze verify`), SSH (`backup-pull`, `host=ssh://`), S3 thật (rclone thật mới thử với thư mục),
  tin Telegram thật, khoá age thật, dữ liệu thật của staging.

# ADR-009: Temporal tự host trên Postgres chung

- Trạng thái: chấp nhận (2026-12-22, P3 Task 2)

## Bối cảnh

P3 cần workflow dài có bước duyệt của con người (spec §2.3, §5.1). Ngân sách: Temporal server + UI ≤ 512 MB (§8),
Postgres chung 512 MB (ADR-004), một VPS nhỏ ở P6.

## Quyết định

- **Tự host** `temporalio/server:1.33.0` + `temporalio/ui:2.61.0`, profile Compose `engine`.
- **Lưu trên Postgres chung**: role `temporal` (không superuser, không CREATEDB) làm chủ hai database riêng `temporal`
  và `temporal_visibility`; `PUBLIC` bị thu hồi quyền trên cả hai. `provision-db.sh` tạo, chạy lại được.
- **Không dùng image `auto-setup`.** Schema dựng bằng job `temporal-schema` (`temporalio/admin-tools:1.33.0`,
  `setup-schema.sh schema`: `setup-schema -v 0.0` rồi `update-schema` tới bản mới nhất) chạy trước server; namespace
  `hub` (retention 7 ngày) tạo bằng job `temporal-namespace` (`setup-schema.sh namespace`) sau khi server healthy.
  Hai job cùng một script; cả hai chạy lại không lỗi.
- **`NUM_HISTORY_SHARDS=4`.** Đủ cho một người dùng; không đổi được sau khi cluster đã tạo (đổi = `make db-reset`).
- **Không publish cổng 7233.** Chỉ container trong Compose network (worker) gọi frontend; frontend chưa bật auth/mTLS
  nên publish ra host là cho mọi tiến trình trên máy quyền điều khiển mọi workflow. UI publish `127.0.0.1:8233` ở dev;
  production dùng SSH tunnel (§3.1, `make engine-ui`).
- Pool mỗi store: default 10, visibility 5 (đo ở ADR-004).
- Client: `hub_common.temporal.connect` có timeout (`asyncio.timeout`), lỗi → `TemporalUnavailable`. Retry policy của
  activity chỉ lấy từ `hub_common.temporal.retry`; `hub_tools.activity_retry_lint` (chạy trong test) chặn lời gọi
  `execute_activity*` thiếu `retry_policy=`.

## Hệ quả

- Postgres chết thì Temporal chết theo; worker phải chịu được Temporal vắng mặt (G2).
- Nâng image Temporal: chạy lại `temporal-schema` là đủ (update-schema đi tiếp từ bản đang có).
- Một tiến trình chạy cả 4 service (frontend, history, matching, worker) và **mỗi service có pool riêng**: trần
  connection là 4 × (10 + 5), không phải 10 + 5 (ADR-004).
- Từ 1.30, image server không còn `config_template.yaml`: template nhúng trong binary. Tên biến môi trường ghi ở
  `docs/notes/p3/task-02-temporal.md`.

## Phương án đã loại

- **Temporal Cloud:** tốn phí cố định, dữ liệu ra ngoài, và mất bài học vận hành (mục tiêu học của dự án).
- **`auto-setup`:** image dành cho thử nghiệm, tự sửa schema mỗi lần server khởi động; production không làm vậy.
- **Postgres riêng cho Temporal:** thêm ~100 MB RAM và một thứ phải backup.
- **SQLite (`temporal server start-dev`):** không giống production, không dùng chung backup với Postgres.
- **Shard 1:** tiết kiệm không đáng kể; 4 để còn chỗ cho song song của history.

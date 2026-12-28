# ADR-024: Lịch sử deploy là file do host ghi

- Trạng thái: chấp nhận (2026-12-28, P7 Task 0)

## Bối cảnh

Hub cần cho xem các lần deploy. `state.json` của `hub_deploy.py` chỉ có bản hiện tại và bản trước, không có giờ hay kết quả.

## Quyết định

- `hub_deploy.py` ghi thêm một dòng JSON vào `/var/lib/hub/deploys/history.jsonl` khi kết thúc mỗi lần deploy, rollback, khôi phục
  hoặc cài lại. Giữ 500 dòng cuối.
- API `ops` đọc thẳng file đó, mount **chỉ đọc**, vào lúc có request.
- Ghi lịch sử hỏng thì **không bao giờ** làm hỏng deploy.

## Hệ quả

- Không có bản sao trong DB nên không bị lệch, và trang này vẫn chạy khi Temporal chết.
- Các lần deploy trước P7 không có trong lịch sử.
- File thiếu hoặc hỏng một dòng thì trang vẫn mở, phần đọc được vẫn hiện.

## Phương án đã loại

- **Workflow chép file vào Postgres:** thêm một bước có thể hỏng và một bản dữ liệu thứ hai.
- **Script deploy ghi thẳng Postgres:** Postgres có thể chính là thứ đang được deploy hoặc đang hỏng.

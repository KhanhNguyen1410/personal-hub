# Task 4: script restart chạy bằng root

- **Đã làm:** `deploy/host/hub_restart.py` restart đúng một worker, khi có đúng một lần duyệt cho worker đó. In một dòng JSON, mã thoát
  0 `restarted`, 3 `refused`, 4 `busy`, 1 `failed`.
- **Vì sao:** đây là chỗ duy nhất của P7 có quyền root. Nó không tin `ops-worker` hay `hub-runner`, mà tự hỏi `core.approvals`.
- **Kiểm:** `uv run pytest tools/hub_tools/tests/unit/test_hub_restart.py tools/hub_tools/tests/integration/test_restart_round_trip.py`.
- **Chưa có:** `sudo`, socket, Ansible (Task 5). Chưa chạy trên máy ảo hay VPS.

## Từng bước, và vì sao theo thứ tự đó

| Bước | Dừng với | Lần duyệt còn dùng được? |
|---|---|---|
| 1. Tên service trong danh sách, id là UUID | `refused` | còn |
| 2. Lấy khoá của deploy, đợi 10 giây | `busy: deploy-running` | còn |
| 3. Đang bảo trì? | `refused: maintenance` | còn |
| 4. Deploy dở? Đã cài bản nào chưa? | `busy: deploy-unfinished`, `refused: nothing-installed` | còn |
| 5. Postgres: có duyệt đúng loại, đúng service, trong 15 phút? | `refused: not-approved` | còn |
| 6. Đúng một container? | `refused: no-container` | còn |
| 7. Đánh dấu đã dùng | `refused: approval-used` | **hết từ đây** |
| 8. `docker restart`, đợi 5 giây, kiểm lại | `failed: restart-failed`, `failed: not-running` | hết |
| 9. Ghi kết quả vào file dấu và journal | | hết |

Bước nào không biết chắc (Docker, Postgres, cờ bảo trì không đọc được) thì `failed` và không restart gì.

## Dễ sai

- **Đánh dấu quá sớm:** workflow gửi lại **cùng** id sau mỗi lần `busy`. Dấu đặt trước bước 2 thì một lần trùng deploy làm mất lần duyệt.
- **Đánh dấu quá muộn:** sau `docker restart` thì mất điện ở giữa sẽ cho restart lần hai.
- **stderr không vào journal ở đây:** Ansible đọc nó. Vì vậy script ghi bằng `syslog`; xem bằng `journalctl -t hub-restart`.
- **`match` với `$` cho lọt dấu xuống dòng ở cuối.** Id đi vào câu SQL và tên file, nên dùng `fullmatch`.
- **`RestartCount` phải đứng yên,** không chỉ `running`: container chết ngay có thể đang `running` ở đúng lúc nhìn.
- **`docker restart -t`,** không dùng tên dài: Docker mới đổi `--time` thành `--timeout`.
- **File trong `/var/lib/hub/restarts/` là dấu "đã dùng".** Xoá một file trong vòng 15 phút sau khi duyệt là cho dùng lại lần duyệt đó.
  File còn `"status": "started"` nghĩa là script bị cắt giữa chừng.
- **Đọc bảng của service nào thì nối bằng role của service đó** (`owner_of`), không bằng `postgres`. Role service là chủ schema của mình, nên
  thay được bảng bằng view gọi hàm, và hàm chạy bằng quyền của người đọc. `SUPERUSER` chỉ dành cho câu hỏi về catalog. `SET ROLE` không đủ: hàm
  gài sẵn gọi `RESET ROLE`. Test `test_a_replaced_table_gets_no_more_power_than_its_owner_has` diễn lại đúng đường này.
- **Thêm file vào `deploy/host/`** thì phải thêm vào `hub_scripts` hoặc `hub_units`, `test_ansible_files.py` canh việc đó.

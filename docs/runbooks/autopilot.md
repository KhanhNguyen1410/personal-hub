# Runbook: chạy task tự động

`make autopilot p=p5` chạy lần lượt các file trong `docs/autopilot/p5/`. Mỗi file là một task và một phiên `claude -p` mới. Chỉ dùng cho plan đã duyệt.

```
make autopilot p=p5                      # tất cả, theo thứ tự tên
make autopilot p=p5 jobs="task-07"       # chỉ một task
tail -f var/autopilot/autopilot.log      # đang tới đâu
touch var/autopilot/STOP                 # dừng trước task kế tiếp (xoá file để chạy lại)
```

- **Sang task sau chỉ khi** phiên trước báo xong, có commit mới, working tree sạch, vẫn ở nhánh cũ, và `make check` do runner tự chạy xanh.
- **Hết hạn mức:** chờ tới giờ reset mà Claude báo, rồi mở lại **đúng phiên đó** (`--resume`).
- **Dừng cả chuỗi:** phiên tự báo `AUTOPILOT: STOPPED`, `make check` đỏ, hoặc 3 lần lỗi hay kết thúc dở. Lý do ở dòng cuối `autopilot.log`; log đầy đủ của
  từng phiên là `var/autopilot/<task>-<giờ>.jsonl`.
- **Chạy lại sau khi dừng:** xử lý lý do, để working tree sạch, rồi gọi `make autopilot` với `jobs=` là các task còn lại.
- **Giết ngay:** `pkill -f hub_tools.autopilot`, rồi xem `git status` và `make down`.
- **Máy phải bật**, WSL và Docker phải chạy. Máy sleep thì mọi thứ đứng lại, thức dậy thì chạy tiếp.

## Chốt an toàn

Phiên chạy ở auto mode; việc gì cần hỏi thì bị từ chối. Push, `gh`, merge, `make trading-*` và `db-reset` bị chặn bằng luật. Nếu một lệnh push vẫn lọt, địa
chỉ push của phiên trỏ vào chỗ không tồn tại. Luật deny trong `.claude/settings.json` vẫn áp dụng.

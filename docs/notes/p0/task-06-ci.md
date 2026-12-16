# Task 6: pre-commit, CI và chặn merge · Những điều cần lưu ý

Code: `.pre-commit-config.yaml`, `.github/workflows/ci.yml`
Kiểm tra: `uv run pre-commit run --all-files`, `make check`, `gh pr checks`

## Dùng thế nào

| Việc | Lệnh |
|---|---|
| Cài hook sau khi clone | `make setup` |
| Chạy mọi hook trên toàn repo | `uv run pre-commit run --all-files` |
| Xem CI của PR hiện tại | `gh pr checks` |
| Xem log lỗi | `gh run view <run-id> --log-failed` |

CI chạy cả `make db-provision` trên stack vừa `up`, để đường chạy lại script luôn được thử.

Luồng vào `main`: nhánh → PR → job `check` xanh → merge.

## Ruleset `protect-main` (cấu hình trên GitHub, không nằm trong repo)

- Áp cho `main`: bắt buộc PR (0 approval), bắt buộc check `check` từ GitHub Actions, cấm force push, cấm xoá.
- Không ai được bypass, kể cả admin. CI hỏng vì lý do ngoài code thì tạm chuyển ruleset sang `disabled`
  ở Settings → Rules → Rulesets, merge, rồi bật lại.
- Không bắt nhánh phải mới nhất so với `main`; hai PR cùng xanh vẫn có thể hỏng khi gộp (CI chạy lại khi push vào `main`).
- Tạo lại repo thì phải tạo lại ruleset bằng tay.

## Cần lưu ý

1. **Tên job `check` là hợp đồng** với ruleset.
2. **Hook chỉ có ở clone đã chạy `make setup`** và bỏ qua được bằng `--no-verify`; CI chạy lại toàn bộ hook.
3. **pre-commit chỉ xem file đã `git add`;** file mới chưa add thì `--all-files` cũng bỏ qua.
4. **Hook gitleaks chỉ quét thay đổi đang staged,** nên ở CI nó không thấy gì. CI có bước riêng quét
   toàn bộ lịch sử (`fetch-depth: 0` + image `gitleaks`). Version ở hai chỗ, nâng thì sửa cả hai.
   Secret đã push lên repo public coi như đã lộ: phải đổi secret, xoá commit là không đủ.
5. **Repo public:** commit bằng email noreply (`git config user.email` đã đặt cho clone này). Clone mới phải đặt lại.
6. **Version action và hook ghim theo tag,** không theo SHA; nâng version bằng tay.
7. `uv run pre-commit autoupdate` không đụng tới hook `local`; version ruff đổi theo `uv.lock`.

## Giới hạn còn lại

- Chưa bật secret scanning / push protection bằng cấu hình của dự án (kiểm tra ở Settings → Code security).
- CI không cache môi trường pre-commit, mỗi lần chạy tải lại hook.

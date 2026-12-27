# CI song song: những điều cần lưu ý

Ngày 26/12/2026, job `check` mất 40–46 phút vì chạy mọi thứ lần lượt trên một máy. Giờ nó được tách thành nhiều job chạy cùng lúc.

## Thời gian cũ nằm ở đâu (run `51904018821`, 45,5 phút)

| Bước | Thời gian | Vì sao |
|---|---|---|
| `pytest` | 16:37 | deploy và restore round trip chiếm khoảng 9 phút; ba test timeout của trading chờ đúng 60 giây mỗi test |
| `paper-smoke` | 13:16 | chờ nến 1 phút đóng và sync mỗi 60 giây, theo đồng hồ thật |
| `obs-smoke` | 6:27 | chờ alert bật rồi tắt |

## Các job bây giờ

| Job | Việc |
|---|---|
| `changes` | PR này có đụng thứ `paper` kiểm không |
| `static` | pre-commit, gitleaks, `make check-static` |
| `tests (ops)` / `tests (rest)` | `make coverage-part`: `ops` là `tools/hub_tools/tests/integration`, `rest` là phần còn lại |
| `coverage` | gộp hai file đo rồi mới so ngưỡng |
| `stack` | smoke, engine-smoke, e2e |
| `obs`, `paper` | mỗi job một stack giả riêng |
| `check` | không test gì, chỉ xem các job trên có xanh hết không |

Trên máy không đổi gì: `make check` vẫn chạy đủ.

## Dễ sai

- **Đừng bỏ `if: always()` ở `check`.** Thiếu nó, một job đỏ làm `check` bị *skipped*, mà GitHub coi required check bị skip là **đạt**: code hỏng merge được.
- **Thêm job kiểm tra mới** thì phải thêm vào `needs` của `check`, nếu không nó đỏ cũng không chặn ai. `CHECKED` trong `test_ci_workflow.py` ghi danh sách này.
- **`paper` chỉ được bỏ qua khi `changes` nói rõ `false`.** `changes` hỏng thì `check` đỏ. Luật nằm ở `hub_tools/ci_verdict.py`, có unit test.
- **Trên `main`, `paper` luôn chạy**, và `images` chờ `check`. Lỗi lọt qua PR làm `main` đỏ, còn staging giữ bản cũ.
- **Service mới mà trading phụ thuộc** thì thêm đường dẫn vào danh sách ở job `changes`.
- **Test mới trong `tools/hub_tools/tests/integration`** tự vào phần `ops`. Phần này chậm hơn hẳn `rest` thì chia lại `OPS_TESTS` trong `Makefile`.
- **File `.coverage.*` bắt đầu bằng dấu chấm**: `upload-artifact` bỏ qua nếu thiếu `include-hidden-files`.

## Khi `main` đỏ vì `paper`

1. `gh run view <id> --log-failed`. Hỏng vì mạng hoặc registry: `gh run rerun <id> --failed`.
2. Lỗi thật mà chưa rõ nguyên nhân: revert PR vừa merge, rồi sửa sau. Staging không bị ảnh hưởng.

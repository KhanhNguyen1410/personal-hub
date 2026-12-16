# Task 1: Monorepo và bộ công cụ Python · Những điều cần lưu ý

Code: `pyproject.toml`, `Makefile`, `tools/hub_tools/` · ADR: `docs/adr/001-monorepo-uv.md`, `005-versions.md`
Kiểm tra: `make setup lint types test`

## Dùng thế nào

| Lệnh | Việc |
|---|---|
| `make setup` | `uv sync`, tạo `.env` nếu chưa có, cài git hook |
| `make lint` / `make format` | kiểm tra / tự sửa style |
| `make types` | mypy strict trên `libs`, `tools`, `services` |
| `make test [s=<package>]` | toàn bộ test (cần Docker), hoặc một package |
| `make test-unit` | test không cần Docker |

Thêm package mới: tạo `libs/<tên>/` hoặc `tools/<tên>/` theo layout `src/`, thêm tên vào dev group và
`[tool.uv.sources]` trong `pyproject.toml`, rồi `uv sync`.

## Cần lưu ý

1. **Chạy trong WSL2,** repo ở `~/personal-hub`. Trên Windows, Smart App Control chặn binary chưa ký (ADR-005).
2. **`members` chỉ có `libs/*` và `tools/*`.** Service đầu tiên ở P1 phải thêm `services/*`, đồng thời sửa
   `testpaths`, `[tool.ruff] src` và `[tool.coverage.run] source`. Target `types` và `test s=` đã tính `services/`.
3. **`.env` không bao giờ bị ghi đè.** Thêm biến vào `.env.example` thì phải tự chép sang `.env` đang có.
4. **Recipe make không dùng cú pháp shell** và phải thụt bằng tab; logic đặt ở `hub_tools`.
5. **Dependency của package** khai trong `pyproject.toml` của package đó, không khai ở dev group của root.
   Máy dev cài chung một `.venv` nên khai thiếu vẫn chạy được, chỉ lộ khi build riêng.
6. **File text dùng LF** (`.gitattributes`).

## Giới hạn còn lại

- Chưa build image hay package riêng cho từng service (từ P6).

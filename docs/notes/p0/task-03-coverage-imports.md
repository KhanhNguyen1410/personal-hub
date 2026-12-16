# Task 3: Coverage gate, import-linter, `make check` · Những điều cần lưu ý

Code: `tools/hub_tools/src/hub_tools/coverage_gate.py`, `.importlinter`
Test: `tools/hub_tools/tests/unit/test_coverage_{gate,config}.py`
Kiểm tra: `make check`

## Dùng thế nào

| Lệnh | Việc |
|---|---|
| `make check` | lint, types, imports, coverage (cần Docker) |
| `make coverage` | test + gate: mỗi package ≥ 70%, `domain/` ≥ 85% |
| `make imports` | kiểm tra chiều phụ thuộc |

Gate trả exit 0 (đạt), 1 (thiếu coverage), 2 (report không dùng được).

## Cần lưu ý

1. **`include_namespace_packages = true` không được bỏ.** Thiếu nó, file chưa được test import sẽ biến mất
   khỏi report và gate xanh giả (đã gặp thật).
2. **Package là thư mục ngay sau `src/`.** File ngoài `src/` không được tính.
3. **`domain/` là thư mục bất kỳ tên `domain`** dưới package.
4. **Cây mã mới (ngoài `libs`, `tools`, `services`) phải thêm vào `[tool.coverage.run] source`,** nếu không
   gate không thấy nó. Cảnh báo `module-not-imported` đã tắt vì `services/` chưa tồn tại; có service rồi thì bật lại.
5. **Package mới phải thêm vào `.importlinter`** (`root_packages`, `modules`).
6. **Contract hiện chỉ tách `hub_common` và `hub_tools`;** contract 4 lớp thêm cùng service đầu tiên ở P1.
7. **import-linter chỉ đọc import tĩnh;** `importlib.import_module("...")` lọt qua.

## Giới hạn còn lại

- Dòng gắn `# pragma: no cover` bị loại khỏi phép tính; chưa có gì kiểm việc lạm dụng.
- Gate chỉ xét ngưỡng theo package và `domain/`, không xét từng file.

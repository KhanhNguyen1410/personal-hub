# ADR-005: Python 3.15, Postgres 19 và môi trường dev WSL2

- Trạng thái: chấp nhận (2026-12-16)

## Bối cảnh

Spec §6 yêu cầu dùng bản ổn định mới nhất mà thư viện hỗ trợ. Máy dev là Windows 11 có bật
Smart App Control, cơ chế này chặn binary chưa ký: `python.exe` trong venv, extension module của
Python do uv tải, và `.pyd` của `mypy`, `librt`.

## Quyết định

- Python 3.15, Postgres 19. `asyncpg` hỗ trợ Postgres tới 19, Temporal hỗ trợ từ 12 trở lên.
- Phát triển trong WSL2 Ubuntu, repo nằm trên filesystem của WSL (`~/personal-hub`).
- Frontend dự kiến cho P1 (đo ngày 2026-12-16): React 19.3, Vite 8.4, TypeScript 7.0,
  TanStack Query 5.108, TanStack Router 1.171, Vitest 5.1. Chốt bằng lockfile ở P1.
- Temporal (P3, kiểm ngày 2026-12-22): `temporalio/server:1.33.0`, `temporalio/admin-tools:1.33.0` (CLI `temporal`
  1.11.0, schema Postgres v12 bản 1.15), `temporalio/ui:2.61.0`, SDK Python `temporalio==1.38.0` (wheel `cp311-abi3`,
  chạy trên 3.15). Persistence plugin `postgres12` chạy được trên Postgres 19.

## Hệ quả

- Giữ được Smart App Control; môi trường dev cùng họ OS với CI `ubuntu-latest`.
- Mọi lệnh `make` chạy trong WSL, không chạy từ PowerShell hay Git Bash của Windows.

## Phương án đã loại

- **Tắt Smart App Control:** mất lớp bảo vệ cho mọi ứng dụng trên máy.
- **Cài Python có chữ ký từ python.org:** `.pyd` của `mypy` và `librt` trên PyPI vẫn bị chặn.

# ADR-001: Monorepo với uv workspace

- Trạng thái: chấp nhận (2026-12-16)

## Bối cảnh

Dự án có nhiều service Python, thư viện dùng chung và contract giữa chúng, do một người phát triển.

## Quyết định

Một repo, một uv workspace, một `uv.lock` chung. Mỗi package dùng layout `src/`.

## Hệ quả

- Đổi `contracts` và nơi dùng nó trong cùng một commit.
- Mọi package dùng chung một version cho mỗi dependency.
- CI chạy cho cả repo, sẽ chậm dần khi repo lớn.

## Phương án đã loại

- **Multi-repo:** đổi `contracts` phải sửa và phát hành ở nhiều repo.
- **Poetry:** không có workspace ở gốc.

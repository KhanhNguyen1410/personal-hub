# ADR-006: Registry tĩnh trong file, cache manifest 15 s

- Trạng thái: chấp nhận (2026-12-18, Khánh chốt)

## Quyết định

- **Danh sách service ở `deploy/registry.yaml`**, không phải service discovery động (Consul, Docker labels). Có ~8 service,
  thêm một dòng khi có UI mới; discovery động cần thêm một thành phần phải chạy và bảo vệ (spec §3.3).
- **Mỗi service tự mô tả menu qua `GET /manifest`** (hợp đồng `contracts/manifest.v1.schema.json`, sinh từ model Pydantic),
  nên Hub không phải biết menu của service nào; chỉ biết tên, URL, tiêu đề, icon, thứ tự.
- **`core` gọi manifest với timeout 2 s, song song, cache 15 s mỗi service, kể cả `unavailable`.** Service chết không làm
  mỗi request chờ 2 s. SPA hỏi lại registry mỗi 10 s. Độ trễ tối đa để menu báo `unavailable` ≈ 15 + 10 + 2 ≈ 27 s,
  trong ngưỡng 30 s của spec §9.
- **Manifest xấu** (không phải JSON, sai schema, > 64 KiB, status ≠ 200) coi như `unavailable`, không làm lỗi cả registry.
- **`path` của menu phải bắt đầu bằng `/hub/`**: một service không gắn được link ra ngoài vào menu.

## Hệ quả

- Đổi registry cần restart `core` (file đọc lúc khởi động). Chấp nhận được ở quy mô này.
- `registry.e2e.yaml` thêm service giả `demo` (profile `e2e`) để test e2e dừng nó và xem menu phản ứng.

# ADR-022: Restart chạy ở host, duyệt được kiểm lại ở chặng cuối

- Trạng thái: chấp nhận (2026-12-28, P7 Task 0)

## Bối cảnh

Spec §5.2: `ops` phục hồi service bằng `ansible-runner`, không có root, không có Docker socket. Quyền restart container gần bằng
quyền root trên máy chủ, còn `ops` là một service web như các service khác và có thể bị chiếm.

## Quyết định

- Container `ops-worker` chỉ gửi **một yêu cầu nhỏ** (playbook, service, id của lần duyệt) qua Unix socket.
- Ở host, `hub-runner` (user riêng, không shell, không thuộc nhóm `docker`) nhận yêu cầu và chạy playbook trong whitelist.
- Playbook gọi `hub_restart.py` qua `sudo` khớp đúng một dạng lệnh. Script này **tự đọc lại** quyết định trong `core.approvals`:
  đúng loại, đúng service, đã duyệt, chưa quá 15 phút, và mỗi lần duyệt chỉ dùng một lần.
- Chỉ restart được `learning-worker` và `trading-worker`. Whitelist có ở bốn lớp, có test so bốn danh sách.

## Hệ quả

- Chiếm được `ops-worker` thì chỉ tạo được yêu cầu duyệt giả; người vẫn phải bấm, hậu quả tối đa là restart một worker.
- `core` hoặc `ops-worker` chết thì không tự phục hồi được, vì chính luồng duyệt cần chúng. `hub-watch` báo ra điện thoại (ADR-023).
- Máy dev không có runner: duyệt ở đó thì sự cố kết thúc `failed`, lý do `runner-unavailable`.
- Trên VPS dùng `ansible-core` 2.21.7, vì 2.22 đòi Python mới hơn bản 3.12 của Ubuntu 24.04.

## Phương án đã loại

- **Chạy `ansible-runner` trong container:** container phải giữ SSH key vào VPS; mất container là mất một shell trên máy chủ.
- **Mount Docker socket:** ai có socket thì có root.
- **Tin id duyệt do `ops` gửi:** kẻ chiếm `ops` chỉ việc bịa một id.

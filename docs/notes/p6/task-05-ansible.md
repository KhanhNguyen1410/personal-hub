# Task 5: Ansible và máy ảo thử

Cách chạy lần đầu với VPS mới: `docs/runbooks/deploy-staging.md`. Máy ảo: `docs/runbooks/vm.md`.

## Lưu ý
- Hai playbook: `bootstrap.yaml` (root, một lần, tạo user `ops`) rồi `site.yaml` (bằng `ops`). Role `ssh` khoá root ngay trong lần chạy đầu của `site.yaml`.
- `make ansible-check` chạy `ansible-lint` và `--syntax-check`; nằm trong `make check` nên CI cũng chạy, không phải sửa `ci.yml`. `uv sync` thường không cài
  nhóm `ops`; lệnh make tự cài.
- Chỉ dùng module `ansible.builtin`. Thêm collection là phải ghim và tải ở CI: `test_only_modules_that_come_with_ansible_core_are_used` sẽ đỏ.
- **Đổi luật firewall:** sửa `hub-firewall.nft.j2` rồi chạy playbook. Trên VPS chỉ `reload`, đừng `restart`: Docker `Requires=` unit này.
- Muốn mở thêm cổng ra ngoài phải sửa **cả hai** chain: `input` (tiến trình trên host) và `forward` (container, so theo cổng publish).
- Bridge của Compose tên `br-*` thì mới ra internet được. Đặt `com.docker.network.bridge.name` khác đi là container mất mạng.
- Cổng publish vào `127.0.0.1` vẫn dùng được qua SSH tunnel (`AllowTcpForwarding local`).
- `/etc/hub` là 0700. Khoá công khai của Khánh và của VPS đọc từ `.sops.yaml`, không khai lần hai trong Ansible.
- Khác mặc định của script (ví dụ `origin` trên máy ảo): đặt `hub_deploy_settings`, `hub_backup_settings` trong inventory, thành `deploy.toml` và `backup.toml`.
- Chỉ Ubuntu 24.04 x86_64: `sudo-rs` của 26.04 từ chối file sudoers có regex (đã thử `visudo -cf`), và nguồn gói đang ghi `noble`.
- `-e ten=false` là **chuỗi**, không phải boolean; vì vậy các `when` dùng `| bool`.
- Hai file khoá ký gói (Docker, Tailscale) ghim SHA-256. Họ đổi khoá thì playbook đỏ: kiểm tay rồi sửa checksum trong `defaults`.

## Đã chứng minh trong container (24/12/2026)
Ubuntu 24.04 có systemd, Docker 29.10.2 thật chạy bên trong, hai mạng (một đóng vai Tailscale), Ansible chạy từ một container khác. Không `--privileged`, không
mount thư mục của host.
- Từ máy trống: `bootstrap` rồi `site` xanh; chạy lần hai `changed=0`, kể cả khi đã có token và timer. Khoá age giữ nguyên.
- Quét đủ 65535 cổng từ mạng "công khai", container publish 80, 443 và 8081: chỉ thấy 80, 443. Khởi động lại Docker, quét lại: như cũ. **Đối chứng:** xoá bảng luật
  thì thấy thêm 22 và 8081.
- SSH công khai không đóng khi: host quản trị không trả lời; SSH được nhưng vào nhầm card mạng. Lần thử thứ hai hỏng thì cửa tự mở lại.
- File luật hỏng: `hub-firewall` failed, Docker không chạy.
- `ops`: 6 lệnh deploy chạy không mật khẩu; đổi `--config`, `run`, thêm tham số, `bash`, `docker` đều bị từ chối. Root và mật khẩu bị SSH từ chối.
- `sshd -T`, `visudo -c`, `systemd-analyze verify`, quyền file; ba service chạy thật bằng systemd tới chỗ thiếu bản phát hành hay Postgres.

## Chưa chứng minh
- Tailscale: chỉ cài gói và đối chiếu cờ của `tailscale up`. Đăng nhập, tên `hub-staging`, SSH qua tailnet: chưa.
- Kernel và boot thật: `roles/base/tasks/kernel.yaml` (swap, tên máy, đồng bộ giờ), luật nạp trước khi card mạng lên, tự khởi động lại sau bản vá. Container mới chỉ
  dựng lại từ image đã cài, luật và Docker tự lên.
- IPv6 từ ngoài: luật chặn, nhưng mạng thử không có IPv6.
- `vm.py`, `make vm-up`, `make vm-check`: chưa chạy với QEMU; mới có unit test cho phần logic.

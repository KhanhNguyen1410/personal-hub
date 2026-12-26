# Runbook: máy ảo thử Ansible

Một máy Ubuntu 24.04 dùng xong xoá, để chạy playbook trước khi đụng VPS. 3 GB RAM: tắt stack dev trước (`make down`).

> Chạy lần đầu 25/12/2026, `make vm-check` 7 passed trong 6 phút 40. Kết quả diễn tập: `docs/notes/p6/task-08-rehearsal.md`.

## Cài một lần (cần sudo)

```bash
sudo apt-get update
sudo apt-get install -y qemu-system-x86 qemu-utils cloud-image-utils openssh-client
sudo usermod -aG kvm "$USER"
```

Mở **terminal mới**, chạy `id -nG`: phải thấy `kvm`. Chưa thấy thì `wsl --shutdown` trong PowerShell (tắt luôn Docker Desktop và mọi phiên
WSL), rồi mở lại.

## Mỗi lần WSL khởi động lại

Card mạng ảo mất khi WSL tắt. Tạo lại:

```bash
sudo ip tuntap add dev hub-vm0 mode tap user "$USER"
sudo ip addr add 192.168.77.1/24 dev hub-vm0
sudo ip link set hub-vm0 up
```

## Dùng

| Lệnh | Việc |
|---|---|
| `make vm-up` | tải image (khoảng 600 MB, chỉ lần đầu, kiểm SHA-256), tạo máy, đợi SSH |
| `make vm-check` | chạy playbook, rồi kiểm từ ngoài: chỉ 80 và 443 mở, cổng container lạ bị chặn, root và mật khẩu bị từ chối, chạy lần hai không đổi gì, khởi động lại Docker và máy thì luật vẫn còn |
| `make vm-down` | tắt và xoá máy. Image tải về được giữ |

`make vm-check` chạy lại được nhiều lần trên cùng một máy. Muốn thử từ đầu: `make vm-down` rồi `make vm-up`.

Thiếu gì thì `make vm-up` dừng và in đúng lệnh cần chạy. File nằm ở `~/.cache/personal-hub-vm`.

## Hai card mạng

- `admin0`: mạng riêng của QEMU, đóng vai Tailscale. SSH đi qua `127.0.0.1:22022`.
  Vì vậy container trong máy ảo **không ra được internet**: internet của máy ảo đi qua `admin0`, và luật chặn container vào mạng quản trị. VPS thì ra được.
- `public0`: nối vào `hub-vm0`, đóng vai internet, địa chỉ `192.168.77.2`. Quét cổng phải quét vào đây: QEMU nhận kết nối trước rồi mới
  hỏi máy ảo, nên quét qua `127.0.0.1` thì cổng nào cũng "mở".

## Lỗi thường gặp

- `ioctl(TUNSETIFF): Device or resource busy` khi tạo card mạng: `hub-vm0` đã có sẵn, bỏ qua lệnh đó, chạy hai lệnh sau.
- `Could not set up host forwarding rule`: cổng 22022 đang có chương trình khác dùng (`docker ps`, `ss -ltnp`).
- `no SSH login after 240 s`: đọc `~/.cache/personal-hub-vm/current/console.log`.
- `failed to initialize kvm`: chưa ở trong nhóm `kvm`, hoặc Windows tắt nested virtualization (`nestedVirtualization=true` trong `.wslconfig`).
- Tailscale thật không được thử ở đây. Lần đầu nó chạy là trên VPS (`deploy-staging.md`).

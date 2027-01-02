# Task 5: runner không có root

- **Đã làm:** `hub-runner.socket` nhận một yêu cầu của `ops-worker`, `hub_runner.py` so nó với whitelist rồi cho Ansible chạy playbook
  `restart_service`, playbook gọi `hub_restart.py` qua `sudo`. Role Ansible `runner` cài tất cả lên máy chủ.
- **Vì sao tách khỏi container:** container không giữ SSH key, không có Docker socket. Chiếm được nó chỉ gửi được một dòng JSON.
- **Kiểm:** `make test s=hub_tools`, `make ansible-check`, và `make vm-check` cho phần systemd, `sudo`, quyền file.

## Ai giữ quyền gì

| Thứ | Thuộc về | Ai dùng được |
|---|---|---|
| `/run/hub-runner/runner.sock` | `hub-app` (uid 10001), 0600 | container có mount thư mục này, tức `ops-worker` |
| `hub_runner.py`, playbook, venv | `root`, chỉ đọc với người khác | `hub-runner` chạy, không sửa được |
| `/etc/sudoers.d/hub-runner` | `root`, 0440 | cho đúng một dạng lệnh |
| lần duyệt | Postgres | `hub_restart.py` tự đọc |

## Dễ sai

- **Đừng siết thêm unit `hub-runner@.service`.** `NoNewPrivileges`, `PrivateDevices`, `SystemCallFilter`... làm `sudo` hỏng. Test
  `test_the_runner_unit_can_still_use_sudo` giữ danh sách.
- **stdout là socket.** `main()` cất socket sang fd khác rồi trỏ stdout về journal; bỏ bước đó thì một dòng `print` làm hỏng câu trả lời.
- **Biến Ansible là template.** `{{ lookup('pipe','id') }}` chạy được lệnh, nên giá trị phải được so với danh sách trước khi tới Ansible.
- **Mã thoát khác 0 không phải lỗi của runner.** `hub_restart.py` thoát 3 khi từ chối, Ansible báo `failed`, câu trả lời vẫn đọc từ stdout.
- **Mount thư mục, không mount file socket.** systemd tạo lại socket thì file cũ trong container trỏ vào hư không.
- **Unit của runner ở role `runner`,** không ở `hub_units`: đổi socket thì phải mở lại nó, và user `hub-app` phải có trước.
- **Đổi phiên bản Ansible:** sửa `requirements.in`, rồi trong thư mục đó chạy `uv pip compile --generate-hashes --python-version 3.12
  --python-platform x86_64-manylinux_2_39 --only-binary :all: requirements.in -o requirements.txt`.
- **Unit không có mạng** (`IPAddressDeny=any`): Docker đi qua Unix socket nên không cần. Playbook mới mà cần mạng thì phải xét lại dòng này.
- **`hub-runner` không có home, và `HOME` là chưa đủ.** Connection `local` lấy home từ `/etc/passwd`, nên phải đặt `ANSIBLE_REMOTE_TMP`. Máy dev
  không lộ lỗi này vì user thật có home; máy ảo bắt được.
- **Timeout phải lồng nhau:** `hub_restart` ≤ 115 giây < Ansible 150 < systemd 180 < `ops` 190. Thêm một lệnh Docker vào script là phải cộng lại.
  Docker quá chậm thì khoá deploy vẫn có thể được nhả khi daemon chưa restart xong; chấp nhận, vì deploy sau đó tự tạo lại container.
- **Test "bị từ chối" phải kiểm lời của `sudo`,** không chỉ mã thoát: script cũng thoát 1 khi không đọc được config.
- **`-e runner_enabled=false` là chuỗi `"false"`,** mà chuỗi không rỗng là đúng. Vì vậy role dùng `runner_enabled | bool`.
- **`hub_restart.py` nhận `PATH` và `DOCKER_HOST` từ môi trường,** nên `sudoers.j2` ghi rõ `env_reset`, `!setenv`, `secure_path`, không dựa vào
  mặc định của Ubuntu.
- **Xem log:** `journalctl -u 'hub-runner@*'` (runner, có output của Ansible khi hỏng), `journalctl -t hub-restart` (script root).

## Tắt khẩn cấp

1. `sudo systemctl disable --now hub-runner.socket`: không nhận yêu cầu mới.
2. `sudo systemctl stop 'hub-runner@*'`: cắt yêu cầu đang chạy, vì bước 1 không làm việc đó.
3. Đặt `runner_enabled: false` cho server trong inventory. Thiếu bước này thì lần `make server-apply` sau mở cửa lại.

Từ đó mọi lần duyệt kết thúc `failed: runner-unavailable`.

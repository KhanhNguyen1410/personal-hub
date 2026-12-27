# Task 9: đưa app lên VPS, từng bước một

Ghi lại đúng những gì đã làm ngày 25–26/12/2026, để học lại. Mỗi bước: **làm gì**, **vì sao**, **kiểm thế nào**, **dễ sai**.
Lệnh đầy đủ và cách xử lý sự cố nằm ở `docs/runbooks/deploy-staging.md`. IP thật không ghi ở đây vì repo công khai.

## Bức tranh chung

```
laptop (WSL) ── git push ──> GitHub ── CI xanh ──> GHCR (image + bản phát hành)
     │                                                  ▲
     │ SSH qua Tailscale                                │ 2 phút hỏi một lần: "có bản mới không?"
     └────────────────────────> VPS ───────────────────┘
                                 └── Traefik :80/:443 <── trình duyệt
```

GitHub không có khoá nào để vào VPS. VPS tự **kéo** bản mới về. JAVA≈: giống Argo CD kéo từ registry, thay vì Jenkins SSH vào máy chủ chạy script.

## Bước 1: DNS
- **Làm gì:** thêm bản ghi `A`, tên `staging`, trỏ về IP của VPS.
- **Vì sao:** trình duyệt cần tên miền để tìm ra máy, và Let's Encrypt chỉ cấp chứng chỉ cho tên miền trỏ đúng về máy đang xin.
- **Kiểm:** tra DNS từ một máy chủ bên ngoài, không tin cache trên laptop.
- **Dễ sai:** quên bấm lưu; có bản ghi `AAAA` cũ trỏ đi nơi khác.

## Bước 2: SSH key
- **Làm gì:** `ssh-keygen -t ed25519` trong **WSL**, dán file `.pub` vào trang Hostinger.
- **Vì sao:** key là một cặp. Nửa công khai đặt trên máy chủ, nửa riêng ở laptop và không rời khỏi đó. Bot dò mật khẩu không dò được key.
- **Kiểm:** `ssh root@<IP>` vào được mà không hỏi mật khẩu root.
- **Dễ sai:** tạo key bên Windows. WSL có thư mục `~/.ssh` riêng nên không thấy key đó.

## Bước 3: Tailscale
- **Làm gì:** cài Tailscale trên laptop, tạo auth key dùng một lần cho VPS.
- **Vì sao:** Tailscale là mạng riêng ảo giữa các máy của mình. Có nó thì đóng được cổng SSH với cả internet mà mình vẫn vào được.
- **Kiểm:** `tailscale status` thấy laptop và `hub-staging`.
- **Dễ sai:** quên **Disable key expiry** cho VPS. Để mặc định thì khoảng 180 ngày sau tự mất đường SSH.

## Bước 4: `make server-bootstrap ip=<IP>`
- **Làm gì:** vào bằng `root` đúng một lần, tạo user quản trị `ops`, gắn SSH key và đặt mật khẩu `sudo`.
- **Vì sao:** `root` làm được mọi thứ và là tên ai cũng đoán được. Từ đây chỉ dùng `ops`; cần quyền cao thì gõ `sudo` kèm mật khẩu.
- **Kiểm:** `PLAY RECAP` có `failed=0`.
- **Đã gặp:** mật khẩu dưới 12 ký tự nên playbook dừng trước khi đổi gì (`changed=0`). Mật khẩu chỉ được đặt lần đầu; chạy lại không
  đổi được, muốn đổi thì chạy `passwd ops` trên VPS bằng root.

## Bước 5: `make server-apply ip=<IP>`
Ansible mô tả **trạng thái muốn có**, không phải danh sách lệnh; chạy lại thì chỉ sửa chỗ còn lệch. Thứ tự có chủ ý:

| Phần (`deploy/ansible/roles/`) | Công việc |
|---|---|
| `base` | giờ chuẩn (mã 2FA phụ thuộc vào giờ), swap, tự cài bản vá bảo mật |
| `ssh` | chỉ nhận key, cấm root và mật khẩu |
| `tailscale` | đưa VPS vào mạng riêng, xong thì xoá auth key |
| `firewall` | chặn mọi cổng, trừ 80 và 443. Cài **trước** Docker, để không có lúc nào cổng của container bị hở |
| `docker` | cài Docker, giới hạn kích thước log |
| `hub` | tạo khoá age của VPS, chép script deploy và backup, cài ba timer |
| cuối cùng | thử SSH qua Tailscale, được thì mới đóng SSH công khai |

- **Vì sao đóng SSH ở cuối:** đóng sớm mà Tailscale hỏng là tự khoá mình ở ngoài. Playbook còn hẹn giờ tự mở lại nếu lần thử sau khi đóng thất bại.
- **Kiểm:** `ok=90 changed=54 failed=0`; `ssh root@<IP>` hết giờ; `ssh hub-staging hostname` vào được.
- **Lúc này app chưa chạy.** Timer còn tắt vì chưa có file bí mật cho VPS.

## Bước 6: file bí mật đã mã hoá
- **Làm gì:** điền khoá công khai của VPS vào `.sops.yaml`, chạy `make staging-secrets`, commit `deploy/secrets/staging.enc.yaml`.
- **Vì sao:** app cần mật khẩu DB và khoá ký JWT, mà repo thì công khai. File được mã hoá cho đúng hai khoá: của Khánh (để cứu dữ liệu) và của
  VPS (để chạy). Khoá riêng của VPS sinh ra trên VPS và không rời khỏi đó.
- **Kiểm:** hook `encrypted-secrets` xanh; `age` mã hoá thử được bằng khoá vừa dán.
- **Dễ sai:** nhầm `age1pq1…` (công khai, gửi được) với `AGE-SECRET-KEY-…` (riêng, không gửi cho ai). Đã push thì coi như không thu hồi được: lộ khoá
  riêng thì phải đổi hết mật khẩu, xoá file không đủ.

## Bước 7: PR, CI, bản phát hành
- **Làm gì:** push, mở PR, CI xanh thì merge. CI trên `main` chạy lại rồi mới build image và đăng bản phát hành lên GHCR.
- **Vì sao:** VPS chỉ thấy thứ đã qua đủ kiểm tra trên `main`. Bản phát hành ghi image theo **digest** (hash nội dung), nên không ai đổi ruột image được.
- **Đã gặp:** CI trên `main` đỏ một lần vì `docker run` trả mã 125 ở `test_log_pipeline`; chạy lại thì xanh. Chưa rõ nguyên nhân vì test không in lỗi của Docker.
- **Dễ sai:** deploy khi CI chưa xong. Bản cũ không có file bí mật, VPS sẽ dừng và không cài gì.

## Bước 8: thử chứng chỉ
- **Làm gì:** chạy một Traefik tạm trên VPS, xin chứng chỉ từ máy chủ **thử** của Let's Encrypt, rồi dọn đi.
- **Vì sao:** Let's Encrypt thật có giới hạn số lần mỗi tuần. DNS hay firewall sai thì nên biết ở máy chủ thử.
- **Kiểm:** `issuer` có `(STAGING) Let's Encrypt`. `unable to get local issuer certificate` là đúng, vì không máy nào tin chứng chỉ thử. Trang trả 502 cũng đúng, vì sau Traefik chưa có gì.
- **Dễ sai:** quên `docker rm -f hub-cert-test`. Nó giữ cổng 80, 443 nên bản thật không lên được.

## Bước 9: `make server-apply` lần hai, không có `ip=`
- **Làm gì:** chạy lại đúng playbook ở bước 5, lần này qua Tailscale. `.sops.yaml` đã đủ hai khoá nên nó bật ba timer.
- **Ba timer:** `hub-deploy` (2 phút một lần), `hub-backup` (02:15 sáng giờ Việt Nam), `hub-backup-check` (kiểm backup có bị cũ không).
  JAVA≈: `@Scheduled`, nhưng do systemd giữ nên app chết thì lịch vẫn chạy.
- **Sau đó VPS tự làm:** kéo image → giải mã bí mật vào RAM → backup (lần đầu bỏ qua vì chưa có dữ liệu) → tạo DB, chạy migration → bật service → xin
  chứng chỉ thật → tự hỏi các đường dẫn qua tên miền → ghi là bản hiện tại.
- **Kiểm:** `make staging-status` có `current:` là một mã commit.
- **Kết quả thật (26/12/2026):** playbook `ok=62 changed=1 failed=0` (chỉ đổi timer, vì mọi thứ khác đã đúng từ bước 5). Deploy từ 05:07:42 tới trước
  05:09:48 UTC, khoảng 2 phút. `/` và `/hub/` trả 200, ba API trả 401 khi chưa đăng nhập, route nội bộ 404, chứng chỉ Let's Encrypt thật tới 26/03/2027.
- **Quét đủ 65535 cổng từ laptop:** chỉ 80 và 443 mở. Hai cổng 7547 và 30005 trả "No route to host" thay vì hết giờ; đây là cổng quản trị router, nhiều khả
  năng nhà mạng chặn dọc đường. `hub_tools.port_scan` khi đó dừng ở trả lời này nên phải quét bằng script tạm; đã sửa sau đó.

## Bước 10: tạo user và bật 2FA trên VPS
- **Làm gì:** trong container `core`, chạy `create-user` rồi `enroll-mfa`.
- **Vì sao:** DB trên VPS mới tinh, không có user nào và không chép user từ máy dev. Không có trang đăng ký công khai, nên chỉ người có `sudo` trên VPS tạo được user.
- **2FA là bắt buộc trên VPS** (`HUB_CORE_MFA_REQUIRED`): user chưa đăng ký thì đúng mật khẩu vẫn không vào được.
- **Kiểm:** đăng nhập bằng mật khẩu + mã thì vào được; chỉ mật khẩu thì bị từ chối.
- **Dễ sai:** không cất 10 mã khôi phục. Mất điện thoại mà không có chúng thì phải SSH vào VPS để đặt lại.
- **Kết quả (26/12/2026):** Khánh đăng nhập được.

## Bước 11: checklist bảo mật trên VPS
- **Làm gì:** thử phá từ ngoài (SSH bằng root, bằng mật khẩu, qua IP công khai), rồi chạy một script `sudo` kiểm những thứ chỉ root thấy.
- **Vì sao:** đọc cấu hình chỉ cho biết ta **định** làm gì. Gõ cửa thật mới biết máy **đang** làm gì.
- **Các mục và ý nghĩa:**

| Mục | Nếu sai thì sao |
|---|---|
| `age.key` là `400 root` | chương trình khác trên máy đọc được khoá, mở được mọi bí mật |
| `/run/hub` là `tmpfs` (RAM) | bí mật đã giải mã nằm lại trên ổ đĩa, kể cả khi trả VPS |
| log không có bí mật | ai đọc được log là có mật khẩu |
| container **không** với tới laptop qua Tailscale, còn VPS thì có | một container bị chiếm thành cửa vào mạng riêng của mình |
| bảng firewall họ `inet` | chỉ chặn IPv4, còn IPv6 mở toang |

- **Thử cảnh báo:** cho kiểm tuổi backup chạy **trước** khi có backup nào. Tin `there is no backup at all` tới điện thoại. Cảnh báo chưa thử thì coi như chưa có.
- **Backup đầu tiên:** `hub-20261226T052945Z-daily.tar`, 225 KB, mã hoá cho khoá của Khánh. Kiểm tuổi chạy lại thì đạt.
- **Chưa kiểm:** quét IPv6 từ ngoài, vì laptop không có IPv6.

## Bước 12: kéo backup về và khôi phục thử
- **Làm gì:** `make backup-pull host=hub-staging`, rồi `make restore-drill`.
- **Vì sao:** backup chỉ nằm trên VPS thì mất VPS là mất cả hai. Và backup chưa khôi phục thử thì chưa biết có dùng được không: file có thể hỏng, thiếu, hoặc
  không mở được bằng khoá đang giữ.
- **`restore-drill` làm gì:** giải mã bằng khoá age **riêng** trên laptop, dựng một Postgres tạm không có mạng, khôi phục vào đó, so số dòng và từng
  tài liệu với danh sách ghi lúc backup, rồi xoá Postgres tạm. Không đụng tới dữ liệu trên VPS.
- **Kết quả (26/12/2026):** `596 rows and 0 documents restored and compared in 10 s`. Chưa có tài liệu nào vì staging còn mới, nên phần tài liệu mới chỉ được
  chứng minh trên máy ảo. Đây cũng là lần đầu khoá age thật của Khánh mở được một backup thật.
- **Dễ sai:** mất khoá age riêng là mất **mọi** backup. Bản sao trong trình quản lý mật khẩu chính là để phòng việc này.

## Bước 13: thử đăng nhập khi thiếu yếu tố thứ hai
- **Làm gì:** nhập đúng mật khẩu nhưng sai mã 6 số.
- **Vì sao:** đây chính là tình huống lộ mật khẩu. 2FA chỉ có giá trị nếu lúc đó người lạ vẫn đứng ngoài **và** mình biết chuyện.
- **Kết quả (26/12/2026):** bị từ chối, và Hub tạo thông báo "Đúng mật khẩu nhưng sai mã 2FA".
- **Nhớ:** thấy thông báo này mà không phải mình gõ nhầm thì mật khẩu đã lộ, đổi ngay. Sai mật khẩu thì không có thông báo này, vì bot dò bừa suốt ngày.

## Bước 14: để một PR tự lên staging
- **Làm gì:** merge PR #19 rồi không đụng gì vào VPS nữa. CI trên `main` đăng bản phát hành, `hub-deploy.timer` thấy bản mới và tự cài.
- **Vì sao:** bước 9 chỉ chứng minh cài được lên máy trống. Bước này chứng minh đường đi hằng ngày: đổi bản khi đã có bản đang chạy và có dữ liệu.
- **Vì sao VPS tự kéo mà CI không đẩy:** CI đẩy thì GitHub phải giữ khoá vào VPS. VPS tự kéo thì không ai ngoài mạng riêng cần đường vào.
- **Kết quả (26/12/2026, giờ UTC):** merge 06:47:37, CI trên `main` xong 07:28:50, timer chạy 07:29:30, cài xong 07:31:25. `current` là `8ef2da0`,
  `previous` là `7508b00`. `/` và `/hub/` 200, API của `core`, `learning`, `trading` 401 khi chưa đăng nhập, route nội bộ 404, chứng chỉ hợp lệ.
- **`previous` có giá trị từ lúc này**, nên giờ `make rollback` mới có bản để quay về.
- **CI đỏ một lần trước đó:** Docker Hub trả `502 Bad Gateway` khi tải image Grafana. Đọc log để biết đỏ vì code hay vì hạ tầng: vì hạ tầng thì
  `gh run rerun --failed`, vì code thì sửa.
- **Dễ sai:** gọi một route không có cũng trả 404 y như service hỏng. Muốn biết service sống thì gọi route có thật và chờ 401.

## Bước 15: thử rollback trên VPS
- **Làm gì:** `make rollback`, kiểm web, rồi `make staging-resume retry=1` và chờ VPS tự cài lại bản mới. Trong lúc đó gọi web liên tục để đo gián đoạn.
- **Vì sao:** bản mới có lỗi mà kiểm tra sức khoẻ không thấy thì phải tự tay quay về. Đường lui phải được thử lúc bình thường, không phải lúc đang có sự cố.
- **Rollback làm gì:** đổi image về bản trước, **tạm dừng** tự cập nhật và đánh dấu bản vừa bỏ là `failed`. Không tạm dừng thì 2 phút sau timer lại cài đúng bản lỗi.
- **Rollback không làm gì:** không lùi migration. Vì vậy migration phải tương thích với bản liền trước. Lần này hai bản không khác migration, nên việc đó
  **chưa** được chứng minh trên VPS.
- **Hai cách bật lại:** `make staging-resume` bỏ qua bản `failed` và chờ bản sau, dùng khi bản đó lỗi thật. Thêm `retry=1` thì cài lại chính nó, dùng khi
  thử như lần này hoặc khi lỗi nằm ở VPS.
- **Kết quả (26/12/2026, giờ UTC):** rollback 09:44:24 tới 09:45:45, web gián đoạn khoảng 10–15 giây (502 rồi không trả lời). Bật lại lúc 09:46:00, về
  `8ef2da0` lúc 09:49:32, gồm chờ timer và một backup trước khi cài; lượt này chỉ thấy một nhịp 502. Có thêm hai lần gọi lẻ không trả lời
  ở `/hub/`, chưa rõ do VPS hay mạng ở nhà.
- **Kiểm:** sau mỗi lần đổi, `/` và `/hub/` 200, ba API 401. `make staging-status` cuối cùng: `updates: on`, không còn dòng `failed`.

## Bước 16: đo RAM và xem máy tự sống qua một đêm
- **Làm gì:** đọc `free -m` cho cả máy và `/sys/fs/cgroup/.../memory.stat` cho từng container, xem backup hằng ngày, gọi web liên tục một phút.
- **Vì sao phải chờ:** ngay sau khi khởi động chưa có cache, chưa có rò rỉ, nên số đo luôn đẹp. Chạy lâu mới thấy số thật.
- **Đọc số thế nào:** `memory.current` gồm cả cache mà kernel lấy lại được. Muốn biết chương trình thật sự cần bao nhiêu thì xem `anon` cộng `swap`.
  `memory.events` dòng `max` đếm số lần chạm trần; `oom_kill` khác 0 mới là có tiến trình bị giết.
- **Kết quả (27/12/2026):** cả máy dùng 1,4 / 7,9 GB, 0 OOM. Backup hằng ngày đầu tiên tự chạy lúc 19:15 UTC, 1,6 MB. Web 64 lần gọi trong một phút, không lỗi.
  Bảng đủ và phần ba API bị đẩy ra swap: `docs/learn/harness.md`.
- **Ngoài dự kiến:** VPS tự khởi động lại lúc 20:30 UTC để cài bản vá, đúng như Ansible cấu hình. Mọi thứ tự lên lại mà không ai đụng vào. Đây là lần thử reboot thật
  đầu tiên, và cũng là lý do số đo chỉ có 17 giờ.
- **Dễ sai:** WSL khởi động lại thì ghi đè `/etc/resolv.conf`, nên `ssh hub-staging` báo không tìm thấy tên dù Tailscale vẫn chạy. `tailscale status`
  thấy máy là mạng còn tốt, chỉ hỏng phần tra tên.

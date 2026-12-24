# P6 · Các quyết định (ruling) trong lúc làm

Mỗi dòng: **quyết định — vì sao — giá nếu sai**.

- Ruling (T0): spec P6 mang số v1.12, không phải v1.11 — v1.11 đã có ở nhánh P4b, Khánh chốt 23/12/2026 — giá nếu sai: đổi một dòng.
- Ruling (T0): không sửa bảng môi trường ở spec §8, chỉ sửa hai gạch đầu dòng về VPS — P4b đang sửa đúng dòng staging — giá nếu sai: thêm một xung đột nhỏ khi merge.
- Ruling (T1): user đã đăng ký thiết bị thì luôn bị hỏi mã, kể cả khi `HUB_CORE_MFA_REQUIRED=false` — biến đó nghĩa là "bắt mọi người phải có", không phải "bỏ qua" — giá nếu sai: muốn tắt hẳn phải `reset-mfa`.
- Ruling (T1): Compose để `HUB_CORE_MFA_REQUIRED` mặc định `true`, chỉ `.env.example` đặt `false` — quên cấu hình thì khoá chặt, đúng plan — giá nếu sai: `.env` cũ phải thêm một dòng trước lần `make up` tới.
- Ruling (T1): sai mật khẩu hoặc mã ở trang Bảo mật trả 403 `reauthentication-failed`, một thông điệp cho cả hai — 401 làm FE refresh rồi gửi lại, tức là đoán hai lần — giá nếu sai: người dùng không biết sai cái nào.
- Ruling (T1): sai mã sau khi đúng mật khẩu trả 401 `invalid-mfa-code`, khác với sai mật khẩu — ai thấy được thì đã biết mật khẩu, và `mfa-required` đã nói điều đó — giá nếu sai: không.
- Ruling (T1): một thiết bị đang dùng và một thiết bị chờ trong cùng bảng `user_mfa` (hai unique index một phần) — đổi máy lỗi giữa chừng không khoá mình ở ngoài — giá nếu sai: không.
- Ruling (T1): đổi thiết bị cũng huỷ phiên đang dùng và thay luôn mã khôi phục — đơn giản và chắc hơn việc giữ riêng một phiên — giá nếu sai: phải đăng nhập lại một lần.
- Ruling (T1): thêm `login_mfa_failed` vào metric và một biểu đồ Grafana có sẵn — sai mã sau khi đúng mật khẩu là dấu hiệu lộ mật khẩu — giá nếu sai: một chuỗi metric thừa.
- Ruling (T1): mỗi lần đúng mật khẩu mà sai mã gửi một thông báo, không gộp — backoff theo IP đã giãn chúng ra — giá nếu sai: gõ nhầm mã cũng có tin Telegram, và nhiều IP cùng đoán thì nhiều tin.
- Ruling (T2): dùng thẳng `docker build/push` và trivy qua `docker run`, không thêm action của bên thứ ba — job có quyền ghi package thì càng ít code lạ càng tốt — giá nếu sai: không có cache giữa các lần build, mỗi image chậm thêm vài phút.
- Ruling (T2): quyền ghi package cho cả `images` và `release` — plan ghi "job này" nhưng `release` cũng phải đăng image, và plan đặt tên test là "publishing jobs" — giá nếu sai: không.
- Ruling (T2): `staging` không dời khi `main` đã có commit mới hơn — chạy lại run cũ không được kéo staging lùi — giá nếu sai: hai lần merge sát nhau thì bản đầu không lên staging, chỉ bản sau lên; bản sau hỏng thì staging giữ bản cũ.
- Ruling (T2): quét cả ở PR — biết trước khi merge — giá nếu sai: PR không liên quan có thể đỏ vì một lỗi mới công bố; job này không bắt buộc trong ruleset nên không chặn merge.
- Ruling (T3): chế độ kiểm chặt từ chối mọi quyền của group và other, không chỉ quyền đọc — ai ghi được file khoá thì tráo được khoá của họ vào — giá nếu sai: không, 0400 và 0600 đều qua.
- Ruling (T3): `HUB_CORE_STRICT_KEY_PERMISSIONS` mặc định `false`, ngược với 2FA — khoá dev đang 0644 vì container khác uid, và dev phải giữ nguyên — giá nếu sai: staging quên đặt biến thì không được bảo vệ, nên test của `staging.yaml` phải kiểm biến này.
- Ruling (T4): sops chạy qua image chính thức ghim digest; `age-keygen` qua một image tự build từ bản phát hành, kiểm SHA-256 — dev và CI dùng đúng một bản, không cần sudo — giá nếu sai: lần đầu chậm vì phải tải; máy arm64 phải thêm checksum.
- Ruling (T4): dùng khoá age hậu lượng tử (mặc định của age 1.4.0), vẫn nhận khoá X25519 — bản mã hoá nằm công khai mãi trong git, ai cũng lưu lại để giải sau được — giá nếu sai: khoá công khai dài khoảng 2000 ký tự; đổi lại chỉ cần khoá mới và `make staging-recipients`.
- Ruling (T4): file có hai mục `env` và `core_signing_keys`, khoá ký đặt tên theo `kid` — PEM nhiều dòng không hợp với file env, và xoay cần giữ hai khoá cùng lúc — giá nếu sai: đổi chỗ đọc ở Task 6.
- Ruling (T4): không sinh `HUB_SERVICE_SECRET_TELEGRAM_BOT` — `telegram-bot` không chạy ở staging, bí mật không ai dùng thì không nên có — giá nếu sai: thêm một tên vào `GENERATED`.
- Ruling (T4): thêm `rotate=`, `enter=` và `make staging-recipients` ngoài plan — runbook xoay cần lệnh không bắt người gõ hay nhìn thấy giá trị — giá nếu sai: ít code thừa.
- Ruling (T4): thiếu một trong hai khoá công khai thì dừng, không tạo file cho một người nhận — file chỉ mình Khánh mở được thì VPS không deploy được, và ADR-007 chốt hai người nhận — giá nếu sai: phải có VPS mới tạo được file thật.
- Ruling (T7): `create_backup(target, *, now, job)` thêm `job` (nguồn, khoá công khai, thư mục làm việc, loại) so với plan — hàm phải biết backup cái gì, và test cần thay nguồn — giá nếu sai: đổi một chữ ký.
- Ruling (T7): hai loại backup `daily` và `deploy`, giữ 14 bản **mỗi loại** — đếm chung thì một ngày deploy nhiều lần sẽ đẩy hết bản hằng ngày, trái "giữ 14 ngày" của spec — giá nếu sai: tốn gấp đôi đĩa.
- Ruling (T7): backup chỉ mã hoá cho khoá của Khánh, không cho khoá của VPS — VPS bị chiếm thì các bản cũ vẫn kín — giá nếu sai: khôi phục luôn cần máy của Khánh; thêm một dòng vào `backup-recipients.txt` là đổi được.
- Ruling (T7): `make restore` chạy trên máy Khánh và đẩy qua `docker --host ssh://` — khoá riêng không lên VPS, dữ liệu rõ không nằm trên đĩa VPS — giá nếu sai: tốc độ phụ thuộc mạng nhà.
- Ruling (T7): thêm `hub-backup-check.{service,timer}` ngoài plan — cụm giám sát không chạy ở staging, và chính timer backup hỏng thì không thể tự báo — giá nếu sai: thêm hai file.
- Ruling (T7): cấu hình là `/etc/hub/backup.toml`, không phải env `HUB_*` — script chạy từ cả systemd lẫn deploy, một file cho cả hai — giá nếu sai: đổi `load_config`.
- Ruling (T7): xoá bản cũ thất bại không làm backup thất bại — backup mới đã tốt, deploy không nên dừng vì việc dọn dẹp — giá nếu sai: đĩa đầy dần, và khi đầy hẳn thì backup đỏ.
- Ruling (T7): thêm `restore.py`, `environment.py`, `backup_pull.py` ngoài danh sách file của plan — plan có lệnh make nhưng không nói code ở đâu — giá nếu sai: gộp file.

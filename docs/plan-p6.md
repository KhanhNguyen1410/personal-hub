# P6: CI/CD, staging trên VPS, 2FA và backup (plan chi tiết)

**Đích:** merge vào `main` thì staging tự cập nhật; rollback bằng 1 lệnh; khôi phục thử từ backup thành công; thiếu 2FA thì không đăng nhập được.

**Trạng thái:** Khánh đã duyệt ngày 23/12/2026. Phần "Chi tiết" dưới mỗi task (file, interface, tên test) do Claude thêm lúc bắt đầu; phần còn lại là nguyên văn bản đã duyệt. Quyết định phát sinh ghi ở `docs/notes/p6/rulings.md`.

**Spec:** §3.4 (2FA), §5.2, §8, §9 (P6), §12.2, §12.3, §13 (điểm dừng 2), §15.

> Nhịp làm: mỗi task một phiên, code ở phiên chính. Task 3 trở đi chờ P4b merge; trước khi làm, đọc lại phần "Chi tiết" của task đó vì Compose và spec sẽ đổi sau P4b.

## Đã chốt
- VPS Hostinger KVM 2 (8 GB), Ubuntu LTS bản trơn, thuê ở Task 9. Staging ở `staging.ndk-studio.tech`.
- Hub mở công khai sau HTTPS và 2FA. SSH, Grafana, Temporal UI chỉ vào qua Tailscale.
- VPS tự kéo bản mới; GitHub không có quyền vào VPS. `telegram-bot` và cụm giám sát không chạy ở staging.
- Sửa spec đúng ba chỗ: §8, §12.3, §15 dòng 2.

## Quyết định kỹ thuật tôi chọn (bạn phản đối chỗ nào thì ghi vào đó)
- **Đăng nhập 2FA dùng lại `POST /v1/auth/login`** với trường `code`. Đúng mật khẩu mà thiếu mã thì trả 401 `mfa-required`, Hub hiện ô nhập mã rồi gửi lại. Không thêm loại token mới.
- **Lần đăng ký 2FA đầu tiên làm bằng lệnh trên server**, không làm qua web. Nếu làm qua web, ai lộ được mật khẩu trước sẽ tự gắn điện thoại của họ.
- **Mặc định trong code là bắt buộc 2FA**; chỉ máy dev và CI tắt bằng cấu hình. Quên cấu hình thì hệ thống khoá chặt hơn, không lỏng hơn.
- **"Bản phát hành" là một image nhỏ** chứa file deploy và danh sách digest của mọi image. CI chỉ đăng nó sau khi mọi image đã lên đủ, nên VPS không bao giờ kéo phải bản thiếu.
- **Không bao giờ chạy migration lùi.** Rollback chỉ đổi image, nên migration phải theo kiểu thêm trước, xoá sau.
- **Chỉ mở IPv4.** Docker có thể che IP thật của khách IPv6, khi đó chặn đăng nhập theo IP sẽ chặn nhầm mọi người.
- **Tách role DB cho migration dời sang P8**; ADR-004 hẹn xem lại ở P6, tôi ghi rõ lý do dời.
- **Dependency mới:** Python `pyotp`, `segno` (vẽ mã QR); nhóm riêng cho vận hành `ansible-core`, `ansible-lint`. Công cụ: `sops` 3.13.3, `age` 1.4.0, `trivy` 0.77.0, `rclone` (gửi backup lên S3 sau này). FE không thêm gì.

## Ràng buộc chung
- Nhánh `p6-staging` từ `main`, mỗi task một commit, TDD. Hỏi bạn trước mỗi lần push, merge, và trước mỗi lần chạm VPS hay DNS.
- Tôi không đọc `.env`, `var/secrets/`, `var/keys/` và khoá riêng age. Lệnh sinh bí mật chỉ in tên biến, không in giá trị.
- Repo công khai: không ghi IP của VPS, email hay bí mật chưa mã hoá vào repo. Inventory dùng tên máy Tailscale.
- Không sửa workflow Temporal và history. Không đụng `personal-hub-dev` khi subagent P4b còn chạy.

## Task 0: Quyết định và spec
- [x] ADR-007 SOPS + age; ADR-020 staging trên VPS và Tailscale; ADR-021 phát hành và deploy kiểu kéo. (ADR-019 dành cho P4b.)
- [x] Sửa ba chỗ spec, ghi v1.12 vào nhật ký thay đổi (P5 đã dùng v1.10, P4b dùng v1.11; Khánh chốt lại số 23/12/2026). Đóng sổ P5 trong `progress.md` với bằng chứng CI của PR #15.
- [x] Commit `docs: plan P6 and record the staging decisions`.

**Chi tiết**
- Create: `docs/plan-p6.md`, `docs/adr/007-sops-age.md`, `docs/adr/020-staging-vps-tailscale.md`, `docs/adr/021-pull-deploy.md`, `docs/notes/p6/task-00-decisions.md`, `docs/notes/p6/rulings.md`, `docs/learn/p6.md`.
- Modify: `docs/spec.md` (tiêu đề, §8 phần dưới bảng RAM, §12.3, §14, §15 dòng 2), `docs/adr/004-shared-postgres.md` (dời tách role sang P8), `docs/plan-p5.md`, `docs/progress.md`.
- Kiểm: `git diff main -- docs/spec.md` chỉ có đúng các chỗ trên; `make test s=hub_tools` (test đọc tài liệu và cấu hình) xanh.

## Task 1: 2FA (Opus, vì là cửa bảo mật)
- [x] Migration `core` 0007: bảng `user_mfa` (secret đã mã hoá, `confirmed_at`, `last_used_step`) và `mfa_recovery_codes` (chỉ lưu hash, `used_at`).
- [x] Secret TOTP mã hoá bằng khoá `HUB_CORE_MFA_KEY`. Thiếu khoá khi 2FA đang bật thì `core` không khởi động.
- [x] Test đỏ trước: mã đúng, sai, quá hạn, lệch một nhịp 30 giây; **dùng lại mã vừa dùng bị từ chối**, kể cả hai request song song; mã khôi phục chỉ dùng được một lần; sai mã vẫn tính vào backoff theo IP; sai mật khẩu và sai mã không lộ thêm thông tin cho người chưa biết mật khẩu.
- [x] Bắt buộc 2FA mà user chưa đăng ký: đăng nhập trả 403 `mfa-enrollment-required`, refresh token cũ cũng bị từ chối.
- [x] Lệnh `enroll-mfa` hiện mã QR ngay trong terminal và 10 mã khôi phục; `reset-mfa` cho lúc mất điện thoại. Cả hai huỷ mọi phiên cũ và ghi audit log.
- [x] Hub: ô nhập mã khi đăng nhập, trang "Bảo mật" để đổi thiết bị và tạo lại mã khôi phục (phải nhập lại mật khẩu và mã hiện tại).
- [x] e2e: đăng nhập có 2FA; thiếu mã thì không vào được. Bạn quét thử bằng điện thoại. *(e2e 19 passed, smoke 30 passed ngày 24/12/2026. Khánh quét mã và thử sai mã trên VPS ngày 26/12.)*
- [x] Gọi `reviewer` riêng cho task này. Commit `feat(core): require a second factor at login`.

**Chi tiết: file**
- Create: `services/core/migrations/versions/0007_mfa.py`; `core/domain/mfa.py`; `core/application/second_factor.py`, `core/application/mfa.py`; `core/adapters/db/mfa.py`, `core/adapters/mfa_cipher.py`, `core/adapters/totp.py`, `core/adapters/qr.py`, `core/adapters/http/mfa.py`, `core/adapters/mfa_cli.py`.
- Modify: `core/application/{ports,login,refresh}.py`, `core/domain/errors.py`, `core/adapters/{cli,metrics}.py`, `core/adapters/db/tables.py`, `core/adapters/http/auth.py`, `core/{bootstrap,settings}.py`; `hub_tools/env_file.py` (sinh `HUB_CORE_MFA_KEY`); `.env.example`, `Makefile`, `deploy/compose/compose.yaml` (đúng hai dòng env của `core`).
- FE: `web/src/hub/auth/session.ts`, `web/src/hub/shell/{LoginPage,ShellLayout}.tsx`, `web/src/router.tsx`; tạo `web/src/hub/security/{api.ts,SecurityPage.tsx}`; e2e `web/e2e/mfa.spec.ts`, `web/e2e/totp.ts`.

**Chi tiết: interface**
- Bảng `core.user_mfa`: `id` PK, `user_id` FK, `secret_sealed bytea`, `created_at`, `confirmed_at`, `last_used_step bigint`. Hai unique index một phần: mỗi user tối đa một dòng đã xác nhận và một dòng đang chờ (đổi thiết bị không làm mất thiết bị cũ trước khi máy mới chạy được). `core.mfa_recovery_codes`: PK `(user_id, code_hash)`, `created_at`, `used_at`.
- `MfaDevice(id, user_id, secret (repr=False), created_at)`.
- Port `MfaRepository`: `active(user_id)`, `pending(user_id)`, `start(device, *, proven_by) -> bool`, `cancel(user_id)`, `activate(device, activation) -> bool`, `consume_step(device_id, step) -> bool`, `consume_recovery(user_id, code_hash, *, now) -> bool`, `replace_recovery(proven_by, code_hashes, *, now) -> bool`, `summary(user_id)` (không giải mã), `remove(user_id) -> bool`. `consume_*` là một câu `UPDATE` nguyên tử. `activate` và `remove` tăng `token_version` trong cùng transaction.
- Port `OneTimePasswords`: `new_secret()`, `uri(secret, username)`, `matching_step(secret, code, *, now) -> int | None` (nhận nhịp trước, hiện tại, sau).
- Mã hoá: `MfaCipher` AES-256-GCM, nonce ngẫu nhiên, AAD là `user_id`. Khoá là 32 byte base64url. Chỉ repository biết cipher; use case không thấy.
- `Login.__call__(username, password, *, ip, code=None)`. Thứ tự: giữ chỗ backoff → mật khẩu → mã. `code` là 6 số hoặc mã khôi phục.
- Lỗi HTTP: 401 `mfa-required`, 401 `invalid-mfa-code`, 403 `mfa-enrollment-required`, 409 `mfa-not-enrolled`, 409 `mfa-setup-expired`, 422 `setup-code-rejected`, 403 `reauthentication-failed` (trang Bảo mật; không dùng 401 vì FE sẽ refresh rồi tự gửi lại), 503 `mfa-unavailable` (mất hoặc sai khoá: từ chối, không bỏ qua 2FA).
- API (bearer token, dưới `/v1/auth/2fa` nên đã có rate limit của gateway): `GET ""`; `POST /device` `{password, code}` → `{secret, qr}`; `POST /device/confirm` `{code}` → `{recovery_codes}`; `POST /recovery-codes` `{password, code}` → `{recovery_codes}`. Chưa đăng ký thì không đăng ký được qua web.
- Env: `HUB_CORE_MFA_REQUIRED` (mặc định `true` trong code và trong Compose; `.env.example` đặt `false`), `HUB_CORE_MFA_KEY`.
- User đã đăng ký thì luôn bị hỏi mã, kể cả khi `HUB_CORE_MFA_REQUIRED=false`.
- CLI: `enroll-mfa --username`, `reset-mfa --username`; `make enroll-mfa user=…`, `make reset-mfa user=…`.

**Chi tiết: test**
- `unit/test_totp.py`: `test_current_code_matches_its_step`, `test_one_step_of_drift_is_accepted`, `test_two_steps_of_drift_are_rejected`, `test_wrong_code_does_not_match`, `test_uri_names_the_user_and_the_host`.
- `unit/test_mfa_cipher.py`: `test_sealed_secret_opens_for_its_user`, `test_sealed_secret_of_another_user_is_refused`, `test_wrong_key_is_refused`, `test_missing_key_is_refused`, `test_the_same_secret_seals_differently_each_time`.
- `unit/test_settings.py`: `test_mfa_is_required_by_default`, `test_required_mfa_without_a_key_stops_startup`, `test_malformed_key_is_refused_without_echoing_it`, `test_mfa_can_be_switched_off_without_a_key`.
- `unit/test_login_mfa.py`: `test_right_password_without_a_code_asks_for_it`, `test_wrong_password_never_mentions_mfa`, `test_right_password_and_code_opens_a_session`, `test_used_code_is_rejected`, `test_recovery_code_works_once`, `test_wrong_code_counts_toward_the_ip_backoff`, `test_asking_for_a_code_does_not_reset_the_backoff`, `test_enrolled_user_is_asked_even_when_mfa_is_optional`, `test_unenrolled_user_is_refused_when_mfa_is_required`, `test_no_session_is_stored_before_the_second_factor`.
- `unit/test_refresh.py`: `test_refresh_is_rejected_for_an_unenrolled_user_when_mfa_is_required`.
- `unit/test_mfa.py`: đổi thiết bị và tạo lại mã đòi mật khẩu và mã; hết hạn 10 phút; sai mã không kích hoạt.
- `integration/test_mfa_repository.py`, `integration/test_mfa_api.py` (gồm `test_same_code_sent_twice_in_parallel_has_exactly_one_winner`, `test_same_recovery_code_in_parallel_has_exactly_one_winner`), `integration/test_mfa_cli.py`, `integration/test_migrations.py`.
- FE: `web/tests/LoginPage.test.tsx`, `web/tests/SecurityPage.test.tsx`. e2e: `web/e2e/mfa.spec.ts` (viết, chưa chạy tới khi P4b nhả stack).
- Kiểm: `make check`; `npx playwright test --list`.

## Task 2: Build và đăng image
- [x] Job `images` trong `ci.yml`, chạy sau `check`, chỉ khi push vào `main`: 6 image (`core`, `learning`, `trading`, `telegram-bot`, `web`, `landing`), tag theo SHA, ghi lại digest. Quyền ghi package chỉ cấp cho job này.
- [x] PR chỉ build để kiểm, không đăng. Các action ghim theo commit SHA. Job trên `main` không bị lần push sau huỷ giữa chừng.
- [x] `trivy` quét image: lỗi CRITICAL đã có bản vá thì dừng; ngoại lệ phải ghi lý do và ngày hết hạn trong file.
- [x] Job `release` đăng image phát hành và cập nhật con trỏ `staging` ở bước cuối cùng.
- [x] Test `test_ci_workflow.py` canh các điều trên. Việc đăng thật chỉ kiểm được sau khi merge (Task 9).
- [x] Commit `ci: publish images and a release manifest from main`.

**Chi tiết**
- Create: `.github/actions/build-image/action.yml` (nếu lặp), `deploy/release/Dockerfile` (`FROM scratch`, chép `deploy/` và `manifest.json`), `tools/hub_tools/src/hub_tools/release_manifest.py`, `.trivyignore.yaml`.
- Modify: `.github/workflows/ci.yml` (job `images`, `release`; job `check` giữ tên), `tools/hub_tools/tests/unit/test_ci_workflow.py`.
- `release_manifest.py`: `build_manifest(sha, digests: Mapping[str, str]) -> dict`; từ chối khi thiếu image nào trong `IMAGES` hoặc digest sai dạng `sha256:<64 hex>`.
- Test `test_ci_workflow.py`: `test_only_the_publishing_jobs_may_write_packages`, `test_images_are_published_only_from_main`, `test_pull_requests_build_without_pushing`, `test_every_action_is_pinned_to_a_commit`, `test_main_runs_are_not_cancelled_by_the_next_push`, `test_release_waits_for_every_image`, `test_staging_pointer_moves_last`, `test_every_service_with_a_build_is_published`.
- Test `test_release_manifest.py`: `test_missing_image_is_refused`, `test_tag_instead_of_digest_is_refused`, `test_manifest_names_the_commit`. Test `test_trivy_ignores.py`: `test_every_exception_has_a_reason_and_a_future_expiry`.

*(Từ đây chờ P4b xong và merge, vì cùng sửa Compose và cùng cần Docker.)*

## Task 3: Cấu hình staging
- [x] `deploy/compose/staging.yaml` chồng lên `compose.yaml`: dùng image theo digest thay cho `build`, project riêng, `restart: unless-stopped`, giới hạn dung lượng log, không publish cổng Postgres, Temporal, dashboard ra ngoài `127.0.0.1`.
- [x] Bỏ hẳn `HUB_DEV_*` và secret của service client khỏi env của `core`; tạo user bằng lệnh nhập mật khẩu từ bàn phím.
- [x] Traefik cho staging: tắt dashboard không mật khẩu, chứng chỉ Let's Encrypt (thử với máy chủ thử của họ trước để không dính giới hạn), chỉ nhận đúng tên miền, HSTS tăng dần và không áp cho subdomain khác, header không cho Google lập chỉ mục.
- [x] CORS, origin, issuer, địa chỉ landing đọc từ cấu hình thay cho `localhost:8443` đang ghi cứng; dev giữ nguyên hành vi.
- [x] Khoá ký JWT quyền 0400 đúng chủ sở hữu; ở staging `core` từ chối khởi động nếu file khoá cho người khác đọc.
- [x] Test: đọc cấu hình Compose đã ghép, không service nào mở cổng lạ, dùng tag thay digest, hay còn biến dev; các biến thể đường dẫn không lách được route nội bộ `/v1/auth/token`.
- [x] Commit `feat(deploy): add the staging configuration`.

**Chi tiết**
- Create: `deploy/compose/staging.yaml`, `deploy/traefik/traefik.staging.yaml`, `deploy/traefik/dynamic-staging/`, `tools/hub_tools/tests/integration/test_staging_compose.py`, `services/core/tests/unit/test_key_permissions.py`.
- Modify: `deploy/traefik/dynamic/middlewares.yaml` (origin CORS đọc từ env), `core/adapters/keys/keyring.py` (`load_keyring(directory, *, strict_permissions: bool)`), `core/settings.py` (`HUB_CORE_STRICT_KEY_PERMISSIONS`), `Makefile` (`staging-config`).
- Test (đọc `docker compose config --format json` của bộ file đã ghép): `test_only_the_gateway_publishes_public_ports`, `test_every_image_is_a_digest`, `test_no_service_is_built_on_the_host`, `test_core_has_no_dev_credentials`, `test_mfa_is_required_in_staging`, `test_every_service_restarts_and_caps_its_log`, `test_the_traefik_dashboard_is_off`, `test_no_telegram_bot_and_no_monitoring`.
- Test Traefik thật (testcontainers): `test_internal_token_route_cannot_be_reached_by_path_tricks` (`//`, `%2F`, `..;`, hoa thường, dấu `/` cuối), `test_unknown_host_gets_no_route`, `test_dev_cors_origin_is_unchanged`. Core: `test_group_readable_key_stops_startup_when_strict`.

> Thêm ngoài plan: `deploy/compose/staging.env`, `hub_tools/staging_config.py`, `test_staging_gateway.py`, `landing/nginx.conf.template`.

## Task 4: Bí mật
- [x] `.sops.yaml` với hai người nhận: khoá của bạn và khoá của VPS. `deploy/secrets/staging.enc.yaml` nằm trong repo ở dạng mã hoá. *(Đủ hai khoá, file đã merge ở PR #18.)*
- [x] `make staging-secrets` sinh ngẫu nhiên mọi mật khẩu, khoá JWT, khoá 2FA rồi mã hoá ngay; chạy lại không đổi giá trị cũ.
- [x] Test và gitleaks: file trong `deploy/secrets/` phải mã hoá hết giá trị; commit file chưa mã hoá bị chặn.
- [x] Runbook xoay từng loại bí mật và cách xử lý khi lộ khoá. Thêm luật chặn Claude đọc khoá riêng age vào `.claude/settings.json` (hỏi bạn trước khi sửa).
- [x] **Việc của bạn:** tạo khoá age bằng một lệnh (`make age-key`), cất bản sao vào trình quản lý mật khẩu.
- [x] Commit `feat(deploy): keep staging secrets encrypted in the repository`.

**Chi tiết**
- Create: `.sops.yaml`, `deploy/secrets/staging.enc.yaml`, `tools/hub_tools/src/hub_tools/staging_secrets.py`, `docs/runbooks/rotate-secrets.md`, `docs/runbooks/secrets-leak.md`.
- Modify: `.pre-commit-config.yaml` (hook `encrypted-secrets`), `Makefile` (`staging-secrets`), `.gitignore`; `.claude/settings.json` chỉ sau khi Khánh đồng ý.
- `staging_secrets.py`: `missing_names(encrypted: Mapping) -> list[str]`, `generate(name) -> str`, `is_fully_encrypted(document: Mapping) -> bool`. Bản rõ đi qua stdin của `sops`, không ghi ra đĩa.
- Test: `test_second_run_keeps_existing_values`, `test_only_names_are_printed`, `test_plain_value_in_the_secrets_folder_is_refused`, `test_every_secret_the_staging_compose_reads_is_generated`, `test_file_is_encrypted_for_both_recipients` (khoá age tạm, `sops` thật).

## Task 5: Ansible và máy ảo thử
- [x] `make vm-up` / `vm-down`: máy ảo Ubuntu bằng QEMU trong WSL, 3 GB RAM, dùng xong xoá được. *(25/12/2026: chạy được; đổi cổng SSH sang 22022 vì 2222 đã có chương trình khác dùng.)*
- [x] **Việc của bạn:** cài QEMU và thêm user vào nhóm `kvm` (cần `sudo`, tôi đưa đúng lệnh).
- [x] Role `base` (user, tự cập nhật bản vá, swap, giờ hệ thống), `ssh` (chỉ key, cấm root và mật khẩu), `tailscale`, `firewall`, `docker`, `hub` (thư mục, `sops`, `age`, khoá của VPS, timer). *(Đã chạy trên máy ảo và VPS, gồm Tailscale; VPS tự khởi động lại để vá ngày 26/12 và tự lên lại.)*
- [x] **Chống tự khoá mình ở ngoài:** chỉ đóng SSH công khai sau khi đã SSH thử thành công qua Tailscale. *(Đã chạy với Tailscale thật ngày 25/12/2026.)*
- [x] **Docker đi vòng qua ufw:** kiểm bằng cách quét cổng từ ngoài máy ảo, không chỉ đọc luật firewall. Chỉ được thấy 80 và 443. *(25/12/2026: đã chạy trên máy ảo; VPS chờ Task 9.)*
- [x] Chạy playbook lần hai phải báo không đổi gì; `ansible-lint` vào `make check`.
- [x] Commit `feat(ansible): provision a hardened Docker host`.

**Chi tiết**
- Create: `deploy/ansible/{ansible.cfg,site.yaml}`, `deploy/ansible/inventories/{vm,staging}/`, `deploy/ansible/roles/{base,ssh,tailscale,firewall,docker,hub}/`, `tools/hub_tools/src/hub_tools/vm.py`, `tools/hub_tools/src/hub_tools/port_scan.py`, `docs/runbooks/vm.md`.
- Modify: `pyproject.toml` (nhóm `ops`), `Makefile` (`vm-up`, `vm-down`, `ansible-check`, `check`), `ci.yml`.
- `port_scan.py`: `open_ports(host, ports, *, timeout) -> frozenset[int]`, chạy từ ngoài máy ảo.
- Test unit: `test_inventory_has_no_ip_address_or_email`, `test_public_ssh_closes_only_after_tailscale_was_proven` (thứ tự task trong role). Trên máy ảo (`make vm-check`): `test_only_80_and_443_are_open_from_outside`, `test_a_published_docker_port_is_not_reachable`, `test_root_and_password_logins_are_refused`, `test_second_run_changes_nothing`.

## Task 6: Deploy tự động và rollback
- [x] `deploy/host/hub_deploy.py` chỉ dùng thư viện chuẩn, chạy bằng systemd timer mỗi 2 phút, có khoá để không chạy chồng. *(25/12/2026: đã chạy trên máy ảo; VPS chờ Task 9.)*
- [x] Trình tự: thấy bản mới → kéo đủ image → giải mã bí mật vào RAM (`/run`) → backup → migration → khởi động → kiểm health qua tên miền → ghi là bản hiện tại. *(Đã chạy trên VPS với tên miền và chứng chỉ thật.)*
- [x] Hỏng ở bất kỳ bước nào sau khi khởi động: tự về bản trước, đánh dấu bản lỗi để không thử lại mãi, gửi tin qua **bot cảnh báo** (chỉ gửi, không nghe nên không giành tin). *(Quay về và đánh dấu: đã chạy trên máy ảo. Bot cảnh báo đã nhắn thật từ VPS, nhưng là tin về backup; tin về bản lỗi chưa thấy ngoài đời.)*
- [x] `make staging-status`, `make rollback [to=<sha>]`, `make staging-pause`. Rollback xong thì tạm dừng tự cập nhật, nếu không 2 phút sau nó lại lên bản lỗi. *(25/12/2026: đã chạy trên máy ảo; VPS chờ Task 9.)*
- [x] Test: image thiếu, migration hỏng, health hỏng, mất điện giữa chừng rồi chạy lại, hai lần deploy chồng nhau. Trên máy ảo: đẩy một bản lỗi có chủ ý và thấy nó tự quay về. *(25/12/2026: đã chạy trên máy ảo; VPS chờ Task 9.)*
- [x] Commit `feat(deploy): pull releases and roll back failed ones`.

**Chi tiết**
- Create: `deploy/host/hub_deploy.py`, `deploy/host/hub-deploy.{service,timer}`, `tools/hub_tools/tests/unit/test_hub_deploy.py`, `docs/runbooks/deploy-staging.md`.
- Interface: `State(current, previous, failed: frozenset[str], paused)` lưu `/var/lib/hub/state.json` bằng ghi file tạm rồi `os.replace`; `deploy(release, host: Host) -> Outcome`; `Host` là Protocol (`pull`, `decrypt`, `backup`, `migrate`, `start`, `healthy`, `notify`) để test thay thế. Khoá bằng `fcntl.flock`.
- Test: `test_missing_image_leaves_the_running_release_alone`, `test_failed_migration_does_not_start_the_new_release`, `test_unhealthy_release_rolls_back_and_is_marked_failed`, `test_failed_release_is_not_tried_again`, `test_restart_after_power_loss_finishes_or_rolls_back`, `test_second_deploy_waits_for_the_lock_and_exits`, `test_manual_rollback_pauses_updates`, `test_secrets_are_written_only_under_run`, `test_rollback_never_runs_a_down_migration`.
- Trên máy ảo: đẩy bản lỗi có chủ ý, ghi lại log tự quay về.

## Task 7: Backup và khôi phục
- [x] Hằng ngày: `pg_dump` ba database (`hub`, `temporal`, `temporal_visibility`) rồi **mới** chép file tài liệu, để mọi dòng dữ liệu đều có file đi kèm. Mã hoá bằng age, giữ 14 bản. *(Lịch hằng ngày tự chạy trên VPS từ 26/12/2026. Xoá bản thứ 15: mới có test, chưa đủ ngày để thấy thật.)*
- [x] Đích lưu là cấu hình: thư mục, hoặc S3 qua `rclone`. Máy bạn kéo về bằng `make backup-pull`; backup cũ hơn 26 giờ thì bot cảnh báo nhắn. *(Kéo qua SSH và bot thật: đã chạy. S3 thật: chưa thử, để P8.)*
- [x] `make restore-drill`: khôi phục vào Postgres tạm, so số dòng và kiểm từng file tài liệu; đo thời gian (mục tiêu dưới 2 giờ). `make restore` thật phải gõ lại tên môi trường để xác nhận.
- [x] Công cụ tìm file mồ côi: mặc định chỉ liệt kê, muốn xoá phải thêm cờ.
- [x] Test: file backup hỏng, đĩa đầy, xoá đúng bản cũ thứ 15, thiếu file tài liệu thì báo đỏ.
- [x] Commit `feat(ops): back up and restore the database and the documents`.

**Chi tiết**
- Create: `deploy/host/hub_backup.py`, `deploy/host/hub-backup.{service,timer}`, `tools/hub_tools/src/hub_tools/{restore_drill,orphan_files}.py`, `docs/runbooks/restore.md`.
- Interface: `create_backup(target, *, now) -> Path`, `expired(names, *, keep=14) -> list[str]`, `verify(path) -> Report`; đích là Protocol `BackupTarget` (`put`, `list`, `delete`) với bản thư mục và bản `rclone`.
- Test: `test_dump_is_taken_before_the_files`, `test_fifteenth_backup_is_the_only_one_deleted`, `test_failed_upload_deletes_nothing`, `test_full_disk_leaves_no_half_backup`, `test_corrupt_backup_fails_the_drill`, `test_missing_document_fails_the_drill`, `test_restore_needs_the_environment_name_typed`, `test_orphan_files_are_only_listed_by_default`. `integration/test_restore_round_trip.py` với Postgres thật.

## Task 8: Review và điểm dừng bắt buộc
- [x] `docs/runbooks/security-checklist.md`, `deploy-staging.md`, `restore.md`; làm hết `before-going-live.md`. *(IPv6 từ ngoài chưa quét; các mục còn lại xem checklist.)*
- [x] Diễn tập trọn vòng trên máy ảo: cài từ đầu → deploy → đăng nhập 2FA → rollback → khôi phục. *(25/12/2026, `docs/notes/p6/task-08-rehearsal.md`.)*
- [x] `reviewer` và `/code-review high` trên cả nhánh; sửa mục nên sửa, ghi lý do mục không sửa. `docs/learn/p6.md`.
- [x] **Dừng:** bạn đọc luồng deploy, bí mật và firewall, hỏi xong rồi mới đồng ý push, mở PR và merge.

**Chi tiết**
- Create: `docs/runbooks/security-checklist.md`, hoàn thiện `deploy-staging.md`, `restore.md`, `docs/learn/p6.md`, `docs/notes/p6/task-08-review.md`.
- Mỗi mục trong `security-checklist.md` ghi kèm lệnh kiểm và kết quả thật trên máy ảo. Chạy phần e2e còn nợ của Task 1 (`make e2e`) nếu chưa chạy.
- Kiểm: `make check`, `make vm-check`, `make restore-drill`, `make e2e`.

## Task 9: Lên VPS thật
- [x] **Việc của bạn:** thuê VPS, tạo SSH key và tài khoản Tailscale theo hướng dẫn, xoá bản ghi DNS cũ trỏ về VPS đã hết hạn, thêm bản ghi `A` cho `staging`.
- [x] Merge PR; kiểm image đã lên GHCR và để công khai (bạn bấm nếu GitHub mặc định riêng tư). *(Cả 6 image và bản phát hành đọc được khi không đăng nhập, kiểm 27/12/2026.)*
- [x] Chạy playbook, deploy lần đầu, tạo user và 2FA. Quét cổng từ ngoài: chỉ 80 và 443; kiểm HTTPS và header. *(26/12/2026.)*
- [x] Đủ bốn tiêu chí ở "Đích" trên VPS thật: một PR nhỏ tự lên staging, một lần rollback, một lần khôi phục thử, đăng nhập thiếu mã bị từ chối. *(26/12/2026. Bản khôi phục từ VPS chưa có tài liệu nào; phần tài liệu đã chứng minh trên máy ảo.)*
- [x] Đo RAM sau 24 giờ, ghi vào `learn/harness.md` làm đầu vào cho P8. Đóng phase. *(Đo sau 17 giờ vì VPS tự khởi động lại; Khánh đồng ý đóng với số này.)*

**Chi tiết**
- Không tạo code mới. Bằng chứng ghi vào `docs/progress.md` (che IP), số RAM vào `docs/learn/harness.md`.
- Kiểm: `make staging-status`; `port_scan` từ máy ngoài; `curl -sI https://staging.ndk-studio.tech`; đăng nhập thiếu mã trả 401 `mfa-required`.

## Rủi ro chính
- **Hạn mức phiên:** đây là phase dài nhất; mỗi task tôi commit khi xanh và ghi việc dở vào `progress.md` để làm tiếp được.
- **RAM máy bạn:** máy ảo và stack dev không chạy cùng lúc.
- **VPS là một điểm hỏng duy nhất:** mất VPS thì còn bản backup trên máy bạn, chậm nhất một ngày.

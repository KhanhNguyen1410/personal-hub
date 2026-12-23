# P5 · Các quyết định (ruling) trong lúc làm

Mỗi dòng: **quyết định — vì sao — giá nếu sai**. Quyết định đã chốt trước khi làm nằm ở bảng cuối `docs/plan-p5.md`.

- Ruling (T0): một contract import chung cho 4 lớp `application` thay vì 4 contract — cùng một luật, một chỗ sửa — giá nếu sai: thông báo lỗi dài hơn.
- Ruling (T0–T4): không review từng task bằng subagent; `verifier` cuối Task 2 và 4, review toàn nhánh ở Task 8 — đúng yêu cầu của Khánh — giá nếu sai: lỗi thiết kế lộ muộn hơn.
- Ruling (T1): test Temporal chạy với `TracerProvider` thật (`hub_common.testing.tracing`) — `TracingInterceptor` chỉ chuyển baggage khi có span thật, và Task 2 luôn cài provider — giá nếu sai: process quên `configure_tracing` thì activity rơi về `workflow_run_id`.
- Ruling (T1): lọc bản log uvicorn của lỗi 500 đã được handler ghi (`mark_reported`) — bản đó không có `request_id`, một lỗi thành hai cảnh báo — giá nếu sai: mất một dòng trùng.
- Ruling (T1): `hide_parameters=True` cho engine SQLAlchemy (ngoài danh sách của plan) — lỗi SQL in hash mật khẩu và hash token vào log lưu 7 ngày — giá nếu sai: gỡ lỗi SQL phải tự tìm tham số.
- Ruling (T1): sửa `activity_retry_lint` để bỏ qua `super().execute_activity` — interceptor không phải lời gọi activity từ workflow — giá nếu sai: một workflow gọi qua `super()` không bị bắt.
- Ruling (T1): CLI `request-approval` của `core` cũng dùng `internal_client` — nó gọi `telegram-bot` — giá nếu sai: không.
- Ruling (T0–T4): chạy đúng các phần của `make check` nhưng chia test thành nhiều tiến trình song song rồi gộp coverage — cùng test, cùng ngưỡng, 1,5 phút thay vì 6 — giá nếu sai: lỗi chỉ hiện khi chạy tuần tự; `make check` nguyên bản chạy lại ở Task 4.
- Ruling (T2): gom log + trace (và metric ở Task 3) vào `hub_common.observe` (`observe_process`, `observe_app`) — 4 service lặp cùng 6 dòng và `create_app` vượt 30 câu lệnh — giá nếu sai: thêm một lớp gọi.
- Ruling (T2): `instrument_engine` dùng thẳng `EngineTracer` — `SQLAlchemyInstrumentor.instrument` vá toàn cục và chỉ nhận engine đầu tiên — giá nếu sai: nâng bản `0.67b2` có thể phải sửa dòng này.
- Ruling (T2): hook ghi đè `http.url`, `http.target`, `http.user_agent` — plan cấm query và header trên span mà instrumentation mặc định ghi cả hai — giá nếu sai: khó tra lỗi do query.
- Ruling (T2): log của `opentelemetry.*` tối đa là `warning` — export là best-effort, Collector chết đã có `ObservabilityDown` — giá nếu sai: lỗi cấu hình OTel chỉ hiện ở mức warning.
- Ruling (T2): nâng `mem_limit` 5 process Python từ 160m lên 192m — số đo 125–131 MiB, quy tắc ≥ 1,3 lần — giá nếu sai: trần rộng hơn cần thiết khoảng 30 MiB mỗi container.
- Ruling (T2): RAM `trading-worker` và `telegram-bot` chỉ đo RSS lúc import — không được dùng key Bybit thật, và không muốn bot nhận tin bằng token sắp đổi — giá nếu sai: số thật chỉ có ở Task 7.
- Ruling (T3): method HTTP lạ gom vào `other` (plan chỉ nói `route`) — client gửi được method bất kỳ, tức là tạo chuỗi tuỳ ý — giá nếu sai: không phân biệt được các method lạ.
- Ruling (T3): đếm sự kiện auth trước khi ghi audit log — DB lỗi thì vẫn thấy các lần đăng nhập — giá nếu sai: số đếm lớn hơn audit log vài dòng khi DB chết.
- Ruling (T3): gauge sync để 0 khi process mới khởi động, đúng chữ "chỉ khi thành công" — giá nếu sai: rule `SyncStale` ở Task 5 phải loại giá trị 0 hoặc xét thời điểm khởi động.
- Ruling (T4): test tổng RAM cộng sẵn 96m cho `alertmanager` khi container chưa có — plan để Task 5 thêm container và secret — giá nếu sai: không; Task 5 khai trần khác 96m thì test fail.
- Ruling (T4): chưa cho `alertmanager:9093` vào target của Prometheus — chưa có container thì `up` luôn bằng 0 — giá nếu sai: Task 5 quên thêm thì không biết Alertmanager chết.
- Ruling (T4): Collector xoá `user_agent.original`, `url.query` và phần query của `url.full` (plan ghi "chép nguyên" `collector.yaml`) — ràng buộc chung cấm header và query trên span, Traefik ghi cả hai — giá nếu sai: thiếu dữ liệu khi tra lỗi do query.
- Ruling (T4): tắt plugin tự tải của Grafana và 12 datasource không dùng — mặc định tải ~50 MB không ghim phiên bản mỗi lần khởi động — giá nếu sai: muốn dùng datasource khác thì bỏ tên khỏi danh sách.
- Ruling (T4): mọi service trong `compose.yaml` (cả `demo`, job Temporal) gửi log qua fluentd, không có ngoại lệ — luật đơn giản, quên là test fail — giá nếu sai: thêm vài dòng log ít giá trị.
- Ruling (T4): target của Prometheus mount ở `/etc/prometheus-targets` thay vì `/etc/prometheus/targets` — `/etc/prometheus` là mount chỉ đọc, Docker không tạo được điểm mount bên trong — giá nếu sai: không.
- Ruling (T4): smoke test của learning bật lại container bằng `compose start` thay cho `up` — `up` với một file tạo lại container thiếu overlay — giá nếu sai: container bị xoá giữa test thì `start` không tạo lại.
- Ruling (T4): `deploy/monitoring/loki/rules/README.md` giữ thư mục rule trong git — Loki thoát lúc khởi động nếu thiếu — giá nếu sai: không.
- Ruling (T5): alert từ log chỉ tính dòng có trường `event` (plan không có điều kiện này) — Temporal ghi `error` ở mỗi lần khởi động, 41/41 dòng lỗi đo được là nhiễu — giá nếu sai: lỗi riêng của Temporal hay Traefik chỉ thấy qua `SyncStale`, `GatewayErrors`.
- Ruling (T5): `SyncStale` tính tuổi từ lúc process khởi động khi chưa sync lần nào — gauge bằng 0 làm báo giả mỗi lần restart worker — giá nếu sai: worker restart liên tục dưới 5 phút một lần thì không bắn (`TargetDown`, `process_crashed` bắt).
- Ruling (T5): `GatewayErrors` cần hơn 5 request **lỗi**, không phải hơn 5 request — một lỗi lẻ trong 6 request không đáng một tin — giá nếu sai: lượng truy cập rất thấp thì chỉ có `ErrorWithRequestId`.
- Ruling (T5): thêm `hub_tools.alert_secrets` (ngoài plan), `make up` dừng khi thiếu token — nếu không thì cảnh báo mất trong im lặng — giá nếu sai: chưa có token thì chưa bật được `observability`.
- Ruling (T5): Alertmanager tắt cổng gossip — chỉ có một instance — giá nếu sai: không.
- Ruling (T5): chạy thử bằng máy nhận giả và token giả để ngoài repo — Khánh sẽ bổ sung token sau — giá nếu sai: lỗi riêng của Telegram thật lộ ở bước 5.
- Ruling (T6): panel log của `hub-request` thêm `line_format` để hiện tên service trước mỗi dòng, và không xuống dòng — log của mọi service trộn chung, traceback dài che hết dòng khác — giá nếu sai: phải bấm dòng để đọc đủ.
- Ruling (T6): màu theo tên series (`palette-classic-by-name`), riêng panel từ chối đăng nhập dùng 5 màu đầu của bảng `dataviz` (đã chạy validator trên nền tối) — màu đi theo service, không đổi khi thiếu một series — giá nếu sai: hai service có thể trùng màu.
- Ruling (T6): "Cảnh báo đang bắn" dùng panel `alertlist` của Grafana — đọc được rule của cả Prometheus và Loki (đã thấy trên stack thật), không thêm datasource — giá nếu sai: không thấy silence của Alertmanager.
- Ruling (T6): panel "Thông báo không gửi được" gộp cả `hub_approval_signal_failures_total` — cũng là "không báo được cho bên chờ", và giữ panel có số 0 khi chưa lỗi — giá nếu sai: hai loại lỗi trên một trục.
- Ruling (T6): ô số của worker hiện "Không có dữ liệu" màu chữ thường — mặc định Grafana tô "No data" xanh/đỏ, đọc như trạng thái — giá nếu sai: không.
- Ruling (T6): FE hiện mã yêu cầu cho cả lỗi "Bật lại giao dịch", không chỉ kill switch — cùng một panel, cùng nhu cầu — giá nếu sai: không.
- Ruling (T7): logic `make obs-*` ở `hub_tools.obs_stack`; `up` và `smoke` đọc `docker compose config` rồi mới chạy, dừng nếu sàn không phải `bybit-fake` hay file secret không nằm trong `var/obs-smoke/` — chốt "không chắc thì dừng" thành code — giá nếu sai: thêm một bước vài giây.
- Ruling (T7): máy giả chiếm thêm cổng `127.0.0.1:18099` để test đổi chế độ và đọc tin; worker giả còn chặn tên host `api*.bybit.com` bằng `extra_hosts` — plan không nói cổng điều khiển; chốt thứ hai rẻ — giá nếu sai: không.
- Ruling (T7): stack smoke có user dev và mật khẩu Grafana riêng, chạy profile `web learning engine trading trading-worker observability` (`engine` cần `learning`) — không phụ thuộc `.env`, số đo gần stack thật; `telegram-bot` không chạy vì cần token — giá nếu sai: số đo thiếu bot.
- Ruling (T7): file secret giả 0600, `alertmanager` và `trading-worker` chạy bằng uid người gọi — runner CI không phải uid 1000 — giá nếu sai: không.
- Ruling (T7): `make obs-down` xoá volume của project `personal-hub-obs` — chỉ chứa dữ liệu giả, lần sau bắt đầu sạch — giá nếu sai: mất dữ liệu để soi sau một lần fail (in log trước bằng `make obs-logs`).
- Ruling (T7): fixture tạo lại `alertmanager` và khởi động lại worker trước mỗi test — nhóm lỗi chỉ gửi tin tiếp sau 30 phút, không tạo lại thì lần chạy sau không có tin — giá nếu sai: smoke không thử trường hợp Alertmanager sống lâu.
- Ruling (T7): cả hai `via` đều kiểm alert ở Alertmanager và bộ đếm gửi; `hub` kiểm thêm nội dung tin — phần riêng của `via=telegram` được chạy thử mỗi lần với máy giả — giá nếu sai: không.
- Ruling (T7): quét bí mật bỏ đúng các hằng số bên thứ ba đã thấy (đường dẫn build của Temporal và Go, `TemporalDatetime0N`, `SecP384r1MLKEM1024`) và id span của trace — 1135 chỗ khớp đều thuộc loại này; có test chiều ngược — giá nếu sai: bản image mới sinh hằng số khác thì smoke đỏ, phải thêm vào.
- Ruling (T7): `GOMEMLIMIT` cho Tempo (200MiB) và Loki (230MiB), ngoài danh sách file của plan — Tempo bị OOM kill khi đọc khoảng 50 trace, tức mở trace từ cảnh báo có thể làm mất Tempo — giá nếu sai: GC chạy nhiều hơn một chút.
- Ruling (T7): chia lại RAM cụm quan sát: Grafana 384 → 448, Prometheus 192 → 224, Loki 384 → 288, tổng giữ 1536 — sau smoke Grafana 84% và Prometheus 79% trần — giá nếu sai: Loki thiếu RAM khi truy vấn rộng.
- Ruling (T7): `timeout-minutes` của CI 25 → 35 — job ước khoảng 22 phút, trần bằng đúng mục tiêu thì chập chờn — giá nếu sai: job treo tốn thêm 10 phút.
- Ruling (T8): cửa sổ của hai rule log 5m → 35m (plan và quyết định #12 không nói cửa sổ) — alert hết hạn trước lần gửi kế của nhóm thì không bao giờ được báo, đã tái hiện trên Alertmanager thật — giá nếu sai: nhóm có hơn 5 alert thì tin chỉ liệt kê 5 cái xếp theo label (không theo thời gian), lỗi mới có thể nằm trong "… và N lỗi khác".
- Ruling (T8): không thêm `event` vào `group_by` (reviewer đề nghị) — quyết định #12 đã chốt gộp theo alert + service + activity — giá nếu sai: ở API (không có `activity`), lỗi loại khác của cùng service chờ tới 30 phút.
- Ruling (T8): log `error` của thư viện có `event` = `library_error:<logger>`, nội dung ở `message` — `event` là label của alert và chữ trong tin Telegram — giá nếu sai: tin không nói lỗi gì, phải bấm link.
- Ruling (T8): link trong tin đổi `now-1h` → `now-7d` (bằng retention) — mở tin sau một giờ thì dashboard trống — giá nếu sai: Loki và Tempo quét rộng hơn khi mở link; chưa đo RAM với đủ 7 ngày dữ liệu.
- Ruling (T8): mã lỗi xác thực của Bybit không giữ `retMsg` — 10004 chép lại chuỗi đã ký, gồm API key — giá nếu sai: không biết sàn nói gì thêm ngoài mã.
- Ruling (T8): dòng `DETAIL:` của Postgres bị che ở log (process), span (Collector) và log của chính Postgres (`terse`) — nó chép cả dòng dữ liệu — giá nếu sai: gỡ lỗi ràng buộc phải tự tìm dòng.
- Ruling (T8): sửa luôn các gợi ý rẻ (sampler `ALWAYS_ON`, `hide_input_in_errors` cho token, link, `db-provision --no-recreate`) — mỗi cái vài dòng và đụng ràng buộc hoặc bí mật — giá nếu sai: diff rộng hơn yêu cầu.

### Phát hiện review không sửa (T8)

| Phát hiện | Lý do không sửa | Giá nếu sai |
|---|---|---|
| `autopilot.py`: tên job gõ sai bị bỏ qua im lặng | Phiên tự động không được sửa file này | Tưởng một task đã chạy |
| `autopilot.py`: `rejected` với `resetsAt` cũ lặp mãi | Như trên | Mỗi phút một phiên, tới khi có người dừng |
| `e2e-up` tạo lại container không nạp overlay | Chỉ dùng cho E2E trên stack dev và CI; chạy `make up` lại là đủ | Vài container không gửi log tới lần `up` sau |
| `UNTRACED_URLS` so cả header `Host` | `Host` lạ chỉ làm chính request đó mất trace | Một request của kẻ gửi không có trace |
| `Host` và `X-Request-Id` thô còn trên span và access log của gateway | Không đổi được id nội bộ, không vào tin Telegram | Chuỗi do người lạ chọn nằm 7 ngày trong kho |
| Token bot cảnh báo trong log Alertmanager | Đã thử lỗi kết nối: URL hiện là `<redacted>`, không thấy token; lỗi HTTP từ Telegram thật chưa thử | Token trong `docker logs` (không vào Loki) |
| `GRACEFUL_SHUTDOWN` 10 s bằng grace của Compose | Có từ trước P5, đổi hành vi tắt worker cần đo riêng | Worker đang bận bị SIGKILL, mất span cuối |
| Activity bị huỷ do hết giờ không ghi `error` | Cần thiết kế riêng; `sync_account` đã có `SyncStale` | `scan_market` hết giờ thì không có tin |
| Chưa thử Collector treo (`docker pause`) | Export đã chạy ở thread nền với hàng đợi có giới hạn | Request chậm hoặc worker tắt chậm khi Collector treo |

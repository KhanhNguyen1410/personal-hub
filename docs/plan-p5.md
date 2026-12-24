# P5 Quan sát Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, vì spec §11.7b yêu cầu code ở phiên chính). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: lập 23/12/2026, **Khánh đã duyệt 23/12/2026** (gồm dependency mới, hai dòng spec §6 và §8, và quyết định #10), chưa có code. Khánh đã chốt 4 câu: Loki + Tempo + Prometheus; Grafana với 3 dashboard bằng code; Alertmanager gửi thẳng Telegram bằng bot riêng; tổng `mem_limit` cụm quan sát 1,5 GB. Các điểm còn lại ở bảng "Quyết định đã chốt" cuối file.

**Goal:** Khi một service lỗi, Khánh nhận tin Telegram trong vài phút, bấm link trong tin là thấy log của mọi service và trace của đúng request đó, nối với nhau bằng `X-Request-Id`.

**Architecture:** Service vẫn ghi log JSON ra stdout; Docker logging driver `fluentd` đẩy sang OTel Collector → Loki. Trace đi bằng OTLP/HTTP từ Traefik và các service → Collector → Tempo. Prometheus kéo `/metrics` nội bộ. `request_id` đi HTTP bằng header `X-Request-Id`, đi Temporal bằng OTel baggage do `TracingInterceptor` mang, nên **không sửa code workflow**. Cảnh báo có `request_id` do Loki ruler sinh ra từ log lỗi; cảnh báo "service chết" do Prometheus; cả hai qua Alertmanager → Telegram, không phụ thuộc `core` hay `telegram-bot`.

**Tech Stack:** Image: `otel/opentelemetry-collector-contrib:0.167.0`, `grafana/loki:3.7.11`, `grafana/tempo:3.1.2`, `prom/prometheus:v3.17.0`, `prom/alertmanager:v0.35.1`, `grafana/grafana:13.4.1`. Python (**dependency mới**): `opentelemetry-sdk==1.46.2`, `opentelemetry-exporter-otlp-proto-http==1.46.2`, `opentelemetry-instrumentation-{fastapi,httpx,sqlalchemy}==0.67b2`, `temporalio[opentelemetry]==1.38.0`, `prometheus-client==0.27.0`. Bản mới nhất trên GitHub/PyPI/Docker Hub ngày 23/12/2026; bộ OTel resolve được với `protobuf 7.37.1` của repo.

**Spec:** `docs/spec.md` v1.9: §2 (6), §3.1, §3.4 "Quan sát auth", §5.1, §6 (dòng Quan sát), §7, §8, §9 (P5), §10.5, §12.1, §12.3.

## Khảo sát ngày 23/12/2026

| Đã có | Còn thiếu |
|---|---|
| `hub_common/log.py`: structlog JSON, che field có tên giống bí mật | Log uvicorn chưa đi qua cấu hình này khi chạy thật (uvicorn gắn handler riêng, `propagate=False`); crash của worker ra traceback nhiều dòng, không phải JSON |
| `RequestIdMiddleware` ở cả 4 API: nhận UUID hoặc tạo mới, có trong log, response, problem+json, `core.audit_log`, `core.approvals` | Dừng ở biên mỗi service: httpx nội bộ, Temporal và worker không có `request_id`; `/kill` từ Telegram không có id |
| Traefik access log JSON giữ `X-Request-Id` nếu client gửi | FE không gửi id; Traefik không tự tạo id (service tạo) |
| `/health/live`, `/health/ready` ở 4 API | Worker không có đường nào để biết còn sống; chưa có metric; `FanoutNotifier.failures` và `TemporalApprovalSignaler.failures` ghi "chưa có metrics endpoint (P5)" |
| RAM ≈ 1,0 GB cho 12 container (số P4) | Chưa có cụm quan sát. Docker trên máy có 7,5 GB |

Đã chạy thử (container tạm, đã xoá), nên các dòng sau là số đo, không phải giả định:

- **Log:** Docker Desktop không cho WSL đọc file log của container (mount ra thư mục rỗng) → dùng driver `fluentd`. 300 dòng rồi crash: 301/301 dòng tới Loki, 3/3 lần. Collector tắt: container vẫn khởi động, container đang sống gửi bù sau đó. Container **chết khi Collector đang tắt thì mất log ở Loki** (vẫn còn trong `docker logs`). Dồn 20 000 dòng trong ~1 giây thì mất một phần (Loki có 10 137 và 18 341).
- **RAM** (MiB): Grafana 234–265, Loki 103–245, Tempo 137–140, Collector 107–154, Alertmanager 54–55, Prometheus 39–42.
- **Temporal:** `TracingInterceptor` replay 6/6 history P4 không lệch; `request_id` trong baggage và trace id tới được activity và child workflow. Workflow do Schedule khởi động **không có** baggage, và mỗi lần thử activity là một trace riêng. `activity.info().retry_policy` có giá trị trên server thật, là `None` trên time-skipping server.
- **Cả chuỗi** log lỗi → Loki rule → Alertmanager → `sendMessage` tới máy nhận giả chạy được với đúng các file cấu hình ở Task 4 và 5.

## Global Constraints

- Mọi ràng buộc ở "Global Constraints" của `plan-p0.md` … `plan-p4.md` vẫn áp dụng.
- **P5 không gọi Bybit.** Không chạy `make trading-smoke`, `trading-signal`, `trading-record-fixtures`, `trading-inspect`, và không bật profile `trading-worker` với key thật. Nghiệm thu dùng máy chủ Bybit giả trong `tests/` và key giả.
- **Quan sát chết thì ứng dụng vẫn chạy (G2).** Không service ứng dụng nào `depends_on` cụm quan sát; export trace và log là best-effort, không chặn request, không làm process thoát.
- Không cấu hình `HUB_OBS_*` thì hành vi như P4: không export, không mở cổng metric. `request_id` trong log và qua Temporal thì **luôn** có.
- **Bí mật không vào log, trace, metric, cảnh báo.** Không instrument httpx client của Bybit và client `aiohttp` của aiogram (URL chứa bot token). Không ghi header, body, query vào span.
- `request_id`, `trace_id`, `workflow_id`, `trade_id` **không bao giờ** là label của Prometheus hay label index của Loki (chỉ `service_name` là index). Chúng chỉ là label của *alert*.
- Chỉ `application/` trở ra được log; metric và trace chỉ ở `adapters/`, `bootstrap.py`, `worker.py` và `hub_common`. `domain/` không import `opentelemetry` hay `prometheus_client` (thêm vào `.importlinter`).
- Không mount Docker socket. Không public cổng nào: Grafana, và cổng nhận log `24224`, chỉ bind `127.0.0.1`.
- Không sửa code workflow. Interceptor chỉ đọc; không thêm command vào history.
- Giữ dữ liệu: log và trace 7 ngày, metric 15 ngày.
- Ngoài danh sách ở Tech Stack, không thêm dependency. Cần thì hỏi Khánh.
- **Push và merge: hỏi Khánh trước mỗi lần.** Nhánh `p5-observability`, mỗi task một commit.

## Review Focus

1. **Bí mật lọt vào kho log hoặc trace**: từ P5 log nằm 7 ngày trong Loki, nên lỗi pydantic in giá trị nhập, traceback, URL có token đều thành rò rỉ lâu dài. Task 1 (settings, crash log), Task 2 (span), Task 7 (quét Loki và Tempo thật).
2. **Collector, Loki, Tempo chết hoặc chậm**: request không chậm đi, worker không dừng, `docker stop` không treo. Task 2 (exporter trỏ vào cổng đóng), Task 4 (chạy thật).
3. **Lỗi lặp mỗi phút** (`trading.sync` hỏng cả đêm): Telegram không bị dội tin; tin vẫn nêu được `request_id`. Task 5 (gộp nhóm, `promtool`/`amtool` test).
4. **Lỗi không có request gốc** (Schedule, crash lúc khởi động, worker không lên được): vẫn có cảnh báo, và link vẫn mở được gì đó hữu ích. Task 1 (id thay thế), Task 5 (rule riêng).
5. **Header do client tự gửi** (`baggage`, `traceparent`, `X-Request-Id` không phải UUID): không đổi được `request_id` nội bộ, không chèn được chuỗi lạ vào log hay tin Telegram. Task 1, Task 2.

## Quy trình mở và đóng mỗi task

Giống P4, với `docs/learn/p5.md` (viết trong lúc làm) và `docs/notes/p5/task-NN-<tên>.md`. Thêm:

- Gọi `verifier` ở cuối Task 2, 4, 5, 7.
- Lệnh kiểm tra độc lập thì chạy song song (vd. `make lint`, `make types`, `make imports`, test từng package).
- Khánh hỏi kỹ hơn về Python và performance: `learn/p5.md` phải giải thích contextvars, baggage, histogram và cardinality.

**Việc của Khánh (trước bước chạy thật của Task 5):**
1. Tạo bot thứ hai ở BotFather (vd. "Hub Alerts"), mở chat với nó và bấm **Start** (bot không nhắn trước được).
2. Lưu token vào `var/secrets/alertmanager_bot_token`, chat id vào `var/secrets/alertmanager_chat_id`, `chmod 600`. Claude không đọc hai file này.
3. Đổi bot token cũ của `telegram-bot` (còn treo từ P3), cập nhật `HUB_TELEGRAM_BOT_TOKEN` trong `.env`, trước nghiệm thu ở Task 7.

**Nhánh:** `p5-observability` tách từ `main` (`89d2de6`). Một PR, merge một lần cuối phase bằng merge commit, **sau khi Khánh đồng ý**.

## Tổng quan task

| # | Task | Model | Phụ thuộc |
|---|---|---|---|
| 0 | Dependency, ADR-017/018, sửa spec §6 và §8 | Sonnet | Khánh duyệt plan |
| 1 | Log đủ dùng để tra lỗi; `request_id` xuyên HTTP và Temporal | **Opus** | 0 |
| 2 | Trace: OTel trong service và worker | Sonnet (Opus nếu fail 2 lần) | 1 |
| 3 | Metric: `/metrics` nội bộ, auth, worker | Sonnet | 1 |
| 4 | Cụm quan sát trong Compose, đường log `fluentd`, trace của gateway | Sonnet | 2, 3 |
| 5 | Luật cảnh báo, Alertmanager → Telegram, runbook | Sonnet | 4 · bot riêng cho bước chạy thật |
| 6 | Ba dashboard; FE gửi và hiện mã yêu cầu | Sonnet | 4 |
| 7 | Nghiệm thu: làm `trading-worker` lỗi → cảnh báo → log và trace; CI; RAM | Sonnet (Opus nếu fail 2 lần) | 5, 6 |
| 8 | Review bảo mật (Opus), `learn/p5.md`, đóng phase | Sonnet viết, **Opus** review | 7 |

## Cấu trúc file sau P5 (phần mới)

```
libs/hub_common/src/hub_common/
  log.py                      # + uvicorn qua JSON, process_crashed, trace_id/span_id
  correlation.py              # request_id: contextvar + structlog + baggage, một nơi duy nhất
  web/http_client.py          # internal_client(): httpx gắn X-Request-Id và traceparent
  temporal/interceptors.py    # ActivityContextInterceptor
  otel/{__init__,settings,tracing}.py
  metrics.py                  # server /metrics, HttpMetricsMiddleware, counter dùng chung
deploy/compose/observability.yaml        # 6 container + phần thêm vào service có sẵn
deploy/traefik/traefik.observability.yaml
deploy/monitoring/
  collector.yaml  tempo.yaml
  loki/{loki.yaml, rules/fake/errors.yaml}      # `fake` là tenant khi auth_enabled=false
  prometheus/{prometheus.yaml, rules/services.yaml, tests/services.test.yaml}
  alertmanager/{alertmanager.yaml, alertmanager.smoke.yaml, telegram.tmpl}
  grafana/provisioning/{datasources,dashboards}/hub.yaml
  grafana/dashboards/{hub-overview,hub-trading-worker,hub-request}.json
deploy/compose/obs-smoke.yaml            # Bybit giả, Telegram giả, key giả
tools/hub_tools/src/hub_tools/monitoring_targets.py
services/trading/tests/support/bybit_server.py   # HTTP server giả, stdlib
services/trading/tests/smoke/test_observability.py
docs/runbooks/alerts.md  docs/adr/017-observability-stack.md  docs/adr/018-alert-path.md
```

---

### Task 0: Dependency, ADR, spec

**Files:** Modify `libs/hub_common/pyproject.toml`, `uv.lock`, `.importlinter`, `docs/spec.md`, `docs/progress.md` · Create `docs/adr/017-observability-stack.md`, `docs/adr/018-alert-path.md`, `docs/learn/p5.md` (khung), `docs/notes/p5/task-00-setup.md`

- [x] **Bước 1:** thêm dependency đúng phiên bản ở Tech Stack vào `hub_common` (thay `temporalio==1.38.0` bằng `temporalio[opentelemetry]==1.38.0`), `uv lock`, `uv sync`.
- [x] **Bước 2:** `.importlinter`: thêm `opentelemetry` và `prometheus_client` vào `forbidden_modules` của các contract `*-domain-is-pure`; thêm contract cấm cả hai ở `core.application`, `learning.application`, `telegram_bot.application`, `trading.application`. Thử import `prometheus_client` trong `trading/domain/risk.py` → `make imports` FAIL (dán dòng lỗi), rồi hoàn lại.
- [x] **Bước 3: ADR-017** (kho dữ liệu, driver `fluentd` thay vì Docker socket hay file log, `prometheus-client` thay vì OTel metrics còn beta `0.67b2`, `TracingInterceptor` thay vì `OpenTelemetryPlugin`; phương án loại: Victoria*, Jaeger, Promtail đã hết hỗ trợ từ 2/3/2026, Alloy). **ADR-018** (đường cảnh báo: bot riêng, không qua `core`; hệ quả: ADR-011 giữ nguyên vì mỗi bot một nơi giữ token; giới hạn: cả máy tắt thì không ai báo, xét lại ở P8).
- [x] **Bước 4: Spec v1.10** (Khánh duyệt plan này là duyệt hai dòng): §6 Quan sát → `OpenTelemetry (trace), Prometheus, Grafana, Loki, Tempo, Alertmanager → Telegram bằng bot riêng (ADR-017, 018). Chốt ở P5.`; §8 dòng Prometheus… → `Prometheus + Grafana + Loki + Tempo + Alertmanager + OTel collector | 1,5 GB (trần; đo ~0,75–0,9 GB)`, tổng → `≈ 4 GB`, và câu "prod khoảng 3.5 GB" → `4 GB`. Thêm dòng v1.10 ở §14.
- [x] **Bước 5:** `make check` xanh. **Commit** `chore: add observability dependencies and record the stack decision`.

**Tiêu chí xong:** `make check` xanh, lockfile không đổi `protobuf`, `fastapi`, `httpx`, `sqlalchemy`.

---

### Task 1: Log đủ dùng để tra lỗi; `request_id` xuyên HTTP và Temporal

**Files:** Create `hub_common/correlation.py`, `hub_common/web/http_client.py`, `hub_common/temporal/interceptors.py` · Modify `hub_common/log.py`, `web/request_id.py`, `web/problems.py`, `temporal/client.py`, `temporal/worker.py`, `testing/temporal.py`, `auth/service_token.py` (settings), `db/settings.py`, `services/*/bootstrap.py`, `trading/secrets.py`, `telegram_bot/{settings.py,adapters/telegram/bot.py}` · Test `libs/hub_common/tests/{unit,workflow}/…`, `services/telegram_bot/tests/unit/…`

**Interfaces (Produces):**
```python
# hub_common/correlation.py — nơi DUY NHẤT đặt/đọc request_id; web/request_id.py re-export request_id_var
request_id_var: ContextVar[str | None]
BAGGAGE_KEY: Final = "request_id"


@contextmanager
def request_context(request_id: str) -> Iterator[None]:
    """Bind the id to request_id_var, to structlog's contextvars and to OTel baggage; undo all three."""


def install_propagation() -> None: ...
def request_id_from_baggage() -> str | None: ...  # chỉ trả UUID hợp lệ, khác thì None


# hub_common/web/http_client.py
def internal_client(**kwargs: Any) -> httpx.AsyncClient:
    """An AsyncClient for calls to our own services: adds X-Request-Id when one is bound."""


# hub_common/temporal/interceptors.py
class ActivityContextInterceptor(temporalio.worker.Interceptor): ...


LAST_ATTEMPT_EVENT: Final = "activity_failed"  # level error
RETRY_EVENT: Final = "activity_attempt_failed"  # level warning
```

**Quy tắc:**
- `connect()` luôn truyền `interceptors=[TracingInterceptor()]`; `run_worker()` truyền `interceptors=[ActivityContextInterceptor()]` cho `Worker`. Không đăng ký `TracingInterceptor` ở cả hai chỗ (tài liệu SDK cấm trùng).
- Propagator toàn cục là `TraceContextTextMapPropagator()` (**không** baggage), đặt bởi `correlation.install_propagation()` mà `configure_logging` gọi; vậy header `baggage` của client bị bỏ qua, còn Temporal vẫn mang baggage vì `TracingInterceptor` có propagator riêng.
- `ActivityContextInterceptor`: id = `request_id_from_baggage()`, không có thì `activity.info().workflow_run_id` (UUID; mọi activity của một lượt Schedule chung một id). Bind thêm `workflow_id`, `workflow_run_id`, `activity`, `attempt`.
- Activity ném lỗi: log một dòng rồi `raise` nguyên lỗi. Là **lần cuối** (`error`) khi: `retry_policy is None`; hoặc `maximum_attempts` > 0 và `attempt >= maximum_attempts`; hoặc tên lớp lỗi (với `ApplicationError` là `err.type`) nằm trong `non_retryable_error_types`; hoặc `ApplicationError.non_retryable`. Policy có `maximum_attempts` > 5 (`OUTAGE_TOLERANT`, 100 lần): lần thử thứ 5 cũng là `error`, để không im lặng cả giờ; các lần giữa là `warning`. Còn lại `warning`. `CancelledError` không log.
- `configure_logging`: gỡ handler của `uvicorn`, `uvicorn.error`, `uvicorn.access` và đặt `propagate=True`; bỏ dòng access có path bắt đầu `/health` hoặc `/metrics`; đặt `sys.excepthook` ghi **một** dòng JSON `process_crashed`, level `critical`, kèm `exception`. `KeyboardInterrupt` đi hook gốc.
- Mọi settings có bí mật (`BybitCredentials`, `ServiceClientSettings`, `TelegramSettings`, `DatabaseSettings`) đặt `hide_input_in_errors=True`.
- `internal_client` dùng cho: client gọi `core` của hai worker, client gọi `core`/`trading`/token của bot, client gọi `telegram-bot` và manifest của `core`, JWKS. **Không** dùng cho `BybitClient`.
- `telegram-bot`: outer middleware của `Dispatcher` mở `request_context(str(uuid4()))` cho mỗi update, để `/kill` có id đi tới worker.

- [x] **Bước 1: Test đỏ, `correlation` và HTTP**
```python
def test_request_context_restores_the_previous_id() -> None: ...            # lồng nhau, có exception
def test_baggage_with_a_malformed_id_is_ignored() -> None: ...              # "x\nFAKE" → None
async def test_internal_client_forwards_the_bound_request_id() -> None: ... # respx: header == id
async def test_internal_client_sends_no_header_outside_a_request() -> None: ...
async def test_client_baggage_header_cannot_change_the_request_id(client) -> None:
    # GET với baggage: request_id=<uuid lạ> → response X-Request-Id khác uuid lạ
```
- [x] **Bước 2: Test đỏ, Temporal** (`local_temporal_env`, vì cần `retry_policy` và Schedule thật; theo skill `/temporal-testing`)
```python
async def test_activity_and_child_workflow_log_the_id_of_the_starting_request() -> None: ...
async def test_scheduled_run_uses_its_run_id_as_request_id() -> None: ...
async def test_only_the_last_attempt_is_logged_as_error() -> None:        # maximum_attempts=2 → warning, error
async def test_non_retryable_failure_is_an_error_on_the_first_attempt() -> None: ...
async def test_outage_tolerant_activity_reports_an_error_once_at_the_fifth_attempt() -> None: ...
async def test_interceptor_reraises_the_original_exception_type() -> None: ...
```
Thêm `interceptors=[TracingInterceptor()]` vào `Replayer` trong `replay_directory` → mọi history của `learning` và `trading` vẫn replay xanh.
- [x] **Bước 3: Test đỏ, log**
```python
def test_uvicorn_access_line_is_json_and_health_is_dropped(capsys) -> None: ...
def test_uncaught_exception_is_one_json_line_named_process_crashed() -> None:   # subprocess thật; đúng 1 dòng
@pytest.mark.parametrize("settings", [BybitCredentials, ServiceClientSettings, TelegramSettings, DatabaseSettings])
def test_invalid_settings_never_print_the_value(settings) -> None: ...           # đặt ở package sở hữu từng lớp
async def test_every_telegram_update_gets_its_own_request_id() -> None: ...
```
- [x] **Bước 4:** code tới khi xanh. `learning`, `trading`, `core`, `telegram_bot` chuyển client nội bộ sang `internal_client`.
- [x] **Bước 5: Chạy thật:** `make up profile="web learning engine trading"`, seed, `make morning-plan ttl=30`; `docker compose … logs learning-worker` có dòng JSON với `request_id` = run id; `curl` một request có `X-Request-Id` và thấy id đó ở dòng `uvicorn.access` của service. `make smoke`, `make engine-smoke` xanh.
- [x] **Bước 6: Commit** `feat(common): carry the request id through internal calls and workflows`.

**Tiêu chí xong:** không đổi file history nào; `git diff` không chạm `*workflows.py`.

---

### Task 2: Trace: OTel trong service và worker

**Files:** Create `hub_common/otel/{__init__,settings,tracing}.py` · Modify `log.py`, `web/request_id.py`, `temporal/interceptors.py`, `web/http_client.py`, `services/*/bootstrap.py`, `services/{learning,trading}/src/*/worker.py`, `trading/adapters/bybit/client.py`, `.env.example` · Test `libs/hub_common/tests/unit/test_tracing.py`, `services/trading/tests/unit/test_bybit_client.py`

**Interfaces (Produces):**
```python
class ObservabilitySettings(BaseSettings):  # env_prefix="HUB_OBS_", frozen
    service_name: str = "unknown"
    traces_endpoint: str | None = (
        None  # vd. http://otel-collector:4318/v1/traces; None = không export
    )
    metrics_port: PositiveInt | None = None  # Task 3
    temporal_metrics_port: PositiveInt | None = None  # Task 3


def configure_tracing(settings: ObservabilitySettings) -> Callable[[], None]:
    """Install the global tracer provider; returns shutdown() (flushes for at most 2 s)."""


def instrument_app(app: FastAPI) -> None: ...  # gọi sau cùng trong create_app
def instrument_engine(engine: AsyncEngine) -> None: ...
```
- `BatchSpanProcessor` + `OTLPSpanExporter` (http), timeout export 2 s. `traces_endpoint=None`: vẫn đặt `TracerProvider` để log có `trace_id`, không có exporter.
- `instrument_app`: `FastAPIInstrumentor.instrument_app(app, excluded_urls="health,metrics", exclude_spans=["receive", "send"])`. `RequestIdMiddleware` chạy **bên trong** span này (đã kiểm), nên nó đặt attribute `hub.request_id` lên span hiện tại; `ActivityContextInterceptor` cũng đặt cùng attribute.
- `internal_client` gọi `HTTPXClientInstrumentor.instrument_client(client)` cho **từng** client; không bao giờ gọi `instrument()` toàn cục (nó sẽ bắt cả `BybitClient`).
- `BybitClient.send`: span tay `bybit {method} {path}` chỉ với attribute `http.request.method`, `url.path`, `http.response.status_code`, và `bybit.ret_code`; không query, header, body.
- `log.py`: processor thêm `trace_id` (32 hex) và `span_id` khi span hiện tại hợp lệ.

- [x] **Bước 1: Test đỏ** (`InMemorySpanExporter`, provider tiêm qua fixture, trả lại sau test)
```python
async def test_server_span_carries_the_request_id() -> None: ...
async def test_one_trace_spans_http_workflow_and_activity() -> None:     # FastAPI → start_workflow → activity: cùng trace_id
async def test_failed_activity_span_has_error_status() -> None: ...
def test_log_line_inside_a_span_has_trace_and_span_id(capsys) -> None: ...
async def test_health_probe_makes_no_span() -> None: ...
async def test_bybit_span_holds_no_key_signature_or_query() -> None:      # quét toàn bộ span đã xuất bằng history_secrets.leaks
async def test_bybit_client_sends_no_traceparent_or_request_id() -> None: ...
async def test_unreachable_collector_neither_slows_nor_fails_a_request() -> None:   # endpoint cổng đóng; 20 request < 1 s; shutdown() < 3 s
```
- [x] **Bước 2:** code tới khi xanh; gọi `configure_tracing` ở `create_app` (shutdown trong lifespan) và ở `worker.main` (trước `connect`, shutdown trong `finally`).
- [x] **Bước 3: Đo** `docker stats` của 6 process Python trước và sau, ghi vào `docs/notes/p5/`. Quy tắc trần ≥ 1,3 × số đo: vượt thì nâng `mem_limit` service đó và ghi vào `learn/harness.md`.
- [x] **Bước 4: Commit** `feat(common): trace requests, workflows and activities`.

**Tiêu chí xong:** test bí mật và test Collector chết xanh; `make engine-smoke` xanh khi không đặt `HUB_OBS_*`.

---

### Task 3: Metric: `/metrics` nội bộ, auth, worker

**Files:** Create `hub_common/metrics.py`, `services/core/src/core/adapters/metrics.py` · Modify `auth/dependencies.py`, `temporal/client.py`, `services/*/bootstrap.py`, hai `worker.py`, `core/adapters/notify/fanout.py`, `core/adapters/temporal/signals.py`, `trading/adapters/temporal/ops_activities.py` · Test tương ứng

**Interfaces (Produces):**
```python
def start_metrics_server(
    port: int | None,
) -> None: ...  # prometheus_client.start_http_server; None = không mở


class HttpMetricsMiddleware: ...  # ASGI thuần, như RequestIdMiddleware


async def connect(settings: TemporalSettings, *, metrics_port: int | None = None) -> Client:
    ...
    # metrics_port → Runtime(telemetry=TelemetryConfig(metrics=PrometheusConfig(
    #     bind_address=f"0.0.0.0:{port}", durations_as_seconds=True)))
```

| Metric | Label | Nguồn |
|---|---|---|
| `hub_http_request_duration_seconds` (histogram, bucket 0.01 … 10) | `method`, `route`, `status` | middleware; `route` là template (`/v1/trades/{trade_id}`), không khớp route nào thì `unmatched` |
| `hub_auth_rejections_total` | `reason` = `invalid_token` \| `insufficient_scope` | `install_auth` (§3.4: 401/403) |
| `hub_auth_events_total` | `event` = `login_succeeded` \| `login_failed` \| `login_blocked` \| `refresh_reused` | decorator `MeteredAuditLog` bọc `SqlAuditLog` ở `core.bootstrap`; action khác thì không đếm |
| `hub_notify_failures_total` | `channel` | thay `FanoutNotifier.failures` |
| `hub_approval_signal_failures_total` | – | thay `TemporalApprovalSignaler.failures` |
| `hub_trading_last_sync_timestamp_seconds` (gauge) | – | `SyncActivities.sync_account`, chỉ khi thành công |
| `temporal_*` | của SDK | cổng `temporal_metrics_port` |

Cổng: `9464` cho `metrics_port`, `9465` cho `temporal_metrics_port`; không route qua gateway, không publish.

- [x] **Bước 1: Test đỏ:**
```python
async def test_route_label_is_the_template_not_the_path() -> None: ...
async def test_unknown_paths_share_one_label() -> None: ...  # 50 path lạ → đúng 1 chuỗi `unmatched`
async def test_401_and_403_are_counted_by_reason() -> None: ...
async def test_login_outcomes_and_refresh_reuse_are_counted() -> None: ...
async def test_last_sync_gauge_does_not_move_when_sync_fails() -> None: ...
async def test_no_metrics_port_opens_no_socket() -> None: ...
```
- [x] **Bước 2:** code tới khi xanh. Hai thuộc tính `failures` cũ bị thay, sửa test đang đọc chúng.
- [x] **Bước 3: Chạy thật:** `HUB_OBS_METRICS_PORT=9464` cho `core`; `docker compose exec core python -c "…urlopen('http://127.0.0.1:9464/metrics')"` có `hub_auth_events_total` sau một lần đăng nhập sai. `curl https://localhost:8443/api/core/metrics` không trả metric.
- [x] **Bước 4: Commit** `feat(common): expose internal metrics for HTTP, auth and workers`.

---

### Task 4: Cụm quan sát trong Compose

**Files:** Create `deploy/compose/observability.yaml`, `deploy/monitoring/{collector.yaml,tempo.yaml,loki/loki.yaml,prometheus/prometheus.yaml,grafana/provisioning/datasources/hub.yaml}`, `deploy/traefik/traefik.observability.yaml`, `hub_tools/monitoring_targets.py` · Modify `Makefile`, `.env.example`, `hub_tools/env_file.py` · Test `tools/hub_tools/tests/unit/{test_monitoring_targets,test_observability_compose}.py`, `tools/hub_tools/tests/integration/test_monitoring_config.py`

**Compose.** `observability.yaml` là file **chồng lên** `compose.yaml`: 6 container (profile `observability`) và phần thêm cho service có sẵn. Không bật profile thì `make up` không nạp file này, nên stack và CI hiện tại không đổi.

| Container | `mem_limit` | Volume | Cổng ra host |
|---|---|---|---|
| `otel-collector` | 224m | – | `127.0.0.1:24224` |
| `loki` | 384m | `loki_data:/loki` | – |
| `tempo` | 256m | `tempo_data:/var/tempo` | – |
| `prometheus` (`--storage.tsdb.retention.time=15d`) | 192m | `prometheus_data:/prometheus` | – |
| `alertmanager` (thêm ở Task 5) | 96m | tmpfs `/tmp`, `--storage.path=/tmp/am` | – |
| `grafana` | 384m | – (mọi thứ provision từ git) | `127.0.0.1:${HUB_GRAFANA_PORT:-13000}` |

Tổng 1536 MiB. Healthcheck: chỉ `prometheus` (`/-/ready`), `alertmanager` (`/-/ready`), `grafana` (`/api/health`) có `wget`; ba image kia không có shell nên không đặt healthcheck, Prometheus theo dõi chúng.

Mỗi service ứng dụng (gồm cả `gateway`, `web`, `landing`, `temporal`, `postgres`, hai worker, ba job migrate) nhận:
```yaml
x-logging: &fluentd
  driver: fluentd
  options:
    # WATCH: daemon của Docker nối tới địa chỉ này, không phải container, nên là cổng publish ra host.
    fluentd-address: 127.0.0.1:24224
    fluentd-async: "true"                # không có Collector thì container vẫn khởi động
    fluentd-sub-second-precision: "true"
    tag: '{{index .ContainerLabels "com.docker.compose.service"}}'
```
API và worker thêm `HUB_OBS_SERVICE_NAME` (= tên service Compose), `HUB_OBS_TRACES_ENDPOINT=http://otel-collector:4318/v1/traces`, `HUB_OBS_METRICS_PORT=9464`; worker thêm `HUB_OBS_TEMPORAL_METRICS_PORT=9465`. 6 container quan sát giữ driver mặc định (tránh vòng lặp log).

**`collector.yaml`** (đã chạy thử, chép nguyên; tên mới `fluent_forward`, `otlp_http`; không dùng processor `batch` vì đã bị khai tử):
```yaml
extensions: {health_check: {endpoint: 0.0.0.0:13133}}
receivers:
  otlp: {protocols: {http: {endpoint: 0.0.0.0:4318}}}
  fluent_forward: {endpoint: 0.0.0.0:24224}
processors:
  memory_limiter: {check_interval: 1s, limit_mib: 160, spike_limit_mib: 40}
  transform/logs:
    error_mode: ignore
    log_statements:
      - set(resource.attributes["service.name"], log.attributes["fluent.tag"])
      - delete_key(log.attributes, "fluent.tag")
      - delete_key(log.attributes, "container_name")
exporters:
  otlp_http/loki: {endpoint: "http://loki:3100/otlp", sending_queue: {batch: {}}}
  otlp_http/tempo: {endpoint: "http://tempo:4318", sending_queue: {batch: {}}}
service:
  extensions: [health_check]
  telemetry: {logs: {level: warn}}
  pipelines:
    logs: {receivers: [fluent_forward], processors: [memory_limiter, transform/logs], exporters: [otlp_http/loki]}
    traces: {receivers: [otlp], processors: [memory_limiter], exporters: [otlp_http/tempo]}
```
Thêm `telemetry.metrics` để Prometheus kéo được metric của chính Collector ở `:8888` (phần này chưa chạy thử; kiểm cú pháp bằng `otelcol validate`).

**`tempo.yaml`** và **`loki.yaml`** (đã chạy thử):
```yaml
# tempo.yaml
server: {http_listen_port: 3200}
distributor: {receivers: {otlp: {protocols: {http: {endpoint: "0.0.0.0:4318"}}}}}
storage: {trace: {backend: local, wal: {path: /var/tempo/wal}, local: {path: /var/tempo/blocks}}}
overrides: {defaults: {compaction: {block_retention: 168h}}}
usage_report: {reporting_enabled: false}
# loki.yaml
auth_enabled: false
server: {http_listen_port: 3100, log_level: warn}
common:
  instance_addr: 127.0.0.1
  path_prefix: /loki
  replication_factor: 1
  ring: {kvstore: {store: inmemory}}
  storage: {filesystem: {chunks_directory: /loki/chunks, rules_directory: /loki/rules}}
schema_config: {configs: [{from: 2026-01-01, store: tsdb, object_store: filesystem, schema: v13, index: {prefix: index_, period: 24h}}]}
limits_config: {retention_period: 168h}
compactor: {working_directory: /loki/compactor, retention_enabled: true, delete_request_store: filesystem}
ruler:
  storage: {type: local, local: {directory: /etc/loki/rules}}
  rule_path: /loki/rules-tmp
  alertmanager_url: http://alertmanager:9093
  evaluation_interval: 15s
  enable_alertmanager_v2: true
  ring: {kvstore: {store: inmemory}}
analytics: {reporting_enabled: false}
```
**Prometheus:** `scrape_interval: 15s`; job `platform` (tĩnh: prometheus, loki:3100, tempo:3200, alertmanager:9093, otel-collector:8888, grafana:3000, gateway:8080) và job `hub` (`file_sd_configs: /etc/prometheus/targets/targets.json`, `refresh_interval: 10s`).
```python
# hub_tools/monitoring_targets.py — `make up` gọi trước khi `docker compose up`
def targets_for(profiles: Sequence[str]) -> list[TargetGroup]:
    """Only services whose profile is on are expected to be up, so `up == 0` always means a fault."""


# web → core; learning → learning; engine → learning-worker (:9464 và :9465); trading → trading;
# trading-worker → trading-worker (cả hai cổng); telegram → telegram-bot. Label: service, port="app"|"temporal".
# `core` luôn có. Ghi var/monitoring/targets.json.
```
**Traefik:** `traefik.observability.yaml` = `traefik.yaml` + `metrics.prometheus.entryPoint: traefik` + `tracing: {serviceName: gateway, capturedRequestHeaders: [X-Request-Id], otlp: {http: {endpoint: "http://otel-collector:4318/v1/traces"}}}`; file chồng đổi `command` của `gateway`. Traefik không cho trộn file tĩnh với CLI hay env nên phải là file thứ hai.

**Grafana datasource** (uid cố định `prometheus`, `loki`, `tempo`): Loki có `derivedFields` khớp `"trace_id":\s*"(\w+)"` → `tempo`; Tempo có `tracesToLogsV2` → `loki`, `customQuery: true`, query `{service_name=~".+"} |= "${__span.traceId}"`, mở rộng thời gian ±5 phút. `GF_SECURITY_ADMIN_PASSWORD=${HUB_GRAFANA_ADMIN_PASSWORD:-}`; `env_file.py` sinh giá trị ngẫu nhiên (thêm vào `GENERATED_SECRETS`). Tắt đăng ký, tắt anonymous, tắt analytics.

**Makefile:** `up` thêm `-f deploy/compose/observability.yaml` khi `profile` có `observability`, và gọi `monitoring_targets`. `down`, `build`, `db-reset` luôn nạp cả hai file (không thì container và volume quan sát bị bỏ lại). Thêm `make grafana` in địa chỉ. File chồng không dùng `${VAR:?}`, để `make down` chạy được khi thiếu biến.

- [x] **Bước 1: Test đỏ, unit**
```python
def test_only_enabled_profiles_become_targets() -> None: ...
def test_observability_memory_limits_total_1536_mib() -> None: ...
def test_every_application_service_ships_logs_through_fluentd() -> (
    None
): ...  # service mới quên khai thì fail
def test_no_observability_container_mounts_the_docker_socket() -> None: ...
def test_published_ports_bind_to_loopback_only() -> None: ...
def test_no_application_service_depends_on_observability() -> None: ...
def test_traefik_observability_file_only_adds_tracing_and_metrics() -> (
    None
): ...  # so dict với traefik.yaml
def test_image_tags_are_pinned() -> None: ...
```
- [x] **Bước 2: Integration** (`docker run --rm`, marker `integration`): `promtool check config`; `otelcol-contrib validate --config=`; `loki -verify-config`; `tempo -config.verify=true`. Sửa sai một khoá → FAIL.
- [x] **Bước 3:** code tới khi xanh.
- [x] **Bước 4: Chạy thật** `make up profile="web learning engine trading observability"`, seed, rồi gửi một request có `X-Request-Id`:
  - Loki có dòng của `trading` và `gateway` với id đó; Tempo có trace gồm `gateway` → `trading`.
  - `docker stop` `otel-collector`: `make smoke` vẫn xanh; `docker compose restart trading` xong trong < 30 s. Bật lại: log mới tới Loki. *Nếu `docker stop` của container ứng dụng bị treo:* thêm `fluentd-force-stop-async-send: "true"` và ghi vào notes.
  - `make down` không để lại container; volume còn.
- [x] **Bước 5: Commit** `feat(deploy): add the observability stack behind a Compose profile`.

**Tiêu chí xong:** `make up` không có `observability` cho kết quả `docker compose config` giống trước task (so bằng test hoặc diff dán vào notes).

---

### Task 5: Luật cảnh báo, Alertmanager → Telegram, runbook

**Files:** Create `deploy/monitoring/loki/rules/fake/errors.yaml`, `deploy/monitoring/prometheus/{rules/services.yaml,tests/services.test.yaml}`, `deploy/monitoring/alertmanager/{alertmanager.yaml,telegram.tmpl}`, `docs/runbooks/alerts.md` · Modify `observability.yaml`, `Makefile`, `.env.example` · Test `test_monitoring_config.py`, `test_alert_rules.py`

| Alert | Nguồn | Điều kiện | Mức |
|---|---|---|---|
| `ErrorWithRequestId` | Loki | `sum by (service_name, event, activity, request_id, trace_id) (count_over_time({service_name=~".+"} \| json \| __error__="" \| level=~"error\|critical" \| request_id!="" [5m])) > 0` | critical |
| `ErrorWithoutRequestId` | Loki | như trên với `request_id=""`, `sum by (service_name, event)`; gồm `process_crashed` | critical |
| `TargetDown` | Prometheus | `up{job="hub"} == 0` trong 1 phút | critical |
| `ObservabilityDown` | Prometheus | `up{job="platform"} == 0` trong 5 phút | warning |
| `SyncStale` | Prometheus | `time() - hub_trading_last_sync_timestamp_seconds > 300` và `up{service="trading-worker",port="app"} == 1`, trong 1 phút (bắt cả lúc Temporal chết: không có log lỗi nào) | critical |
| `GatewayErrors` | Prometheus | tỉ lệ 5xx của `traefik_service_requests_total` > 5% trong 5 phút và > 5 request | warning |

Mỗi alert có annotation `summary`, `dashboard_url`, `runbook` (mục trong `docs/runbooks/alerts.md`). Link:
- có id: `http://127.0.0.1:13000/d/hub-request?var-request_id=<id>&var-trace_id=<id>&from=now-1h`
- trading-worker: `/d/hub-trading-worker`; còn lại: `/d/hub-overview`

**`alertmanager.yaml`:**
```yaml
route:
  receiver: telegram
  group_by: [alertname, service_name, service, activity]
  group_wait: 10s
  group_interval: 1m                 # tin "đã hết" tới trong khoảng 1 phút
  repeat_interval: 4h
  routes:
    # WATCH: mỗi lần `sync` lỗi là một request_id mới, tức một alert mới trong nhóm; group_interval
    # ngắn thì mỗi phút một tin. `activity` trong group_by để lỗi KHÁC loại vẫn được báo ngay.
    - matchers: [alertname=~"ErrorWith.*"]
      receiver: telegram-errors
      group_interval: 30m
inhibit_rules:                       # service đã chết thì không báo thêm SyncStale của nó
  - source_matchers: [alertname="TargetDown"]
    target_matchers: [alertname="SyncStale"]
    equal: [service]
receivers:
  - name: telegram
    telegram_configs:
      - bot_token_file: /run/secrets/alertmanager_bot_token
        chat_id_file: /run/secrets/alertmanager_chat_id
        parse_mode: HTML
        send_resolved: true
        timeout: 10s
        message: '{{ template "hub.telegram" . }}'
  - name: telegram-errors            # như trên, nhưng send_resolved: false (một lỗi không "hết")
templates: [/etc/alertmanager/telegram.tmpl]
```
`telegram.tmpl`: dòng đầu `🚨`/`⚠️`/`✅` + tên alert + service; mỗi alert (tối đa **5**, rồi "… và N lỗi khác"): `summary`, `<code>request_id</code>`, `<a href="…">Mở log và trace</a>`. Không đưa nội dung exception vào tin.

Hai secret là Docker secret như ADR-016, nguồn `${HUB_ALERT_SECRETS_DIR:-../../var/secrets}/…`, chỉ `alertmanager` khai; container chạy `user: "${HUB_ALERTMANAGER_UID:-1000}"` để đọc file 0600.

- [x] **Bước 1: Test đỏ:** `promtool test rules` cho từng alert Prometheus (có và không bắn; `SyncStale` không bắn khi worker chết); `amtool check-config`; `amtool config routes test` (`ErrorWithRequestId` → `telegram-errors`, `TargetDown` → `telegram`); test render template bằng `amtool template render` với 7 alert → 5 mục + "2 lỗi khác", và `summary` chứa `<b>` thì bị escape.
- [x] **Bước 2:** test đọc YAML: mọi alert có đủ 3 annotation, và mục runbook tương ứng tồn tại trong `alerts.md`; chỉ `alertmanager` khai hai secret.
- [x] **Bước 3:** code tới khi xanh. `docs/runbooks/alerts.md`: mỗi alert gồm nghĩa · xem gì trước · cách xử lý; cách tạo bot và lưu token; cách tắt tạm (`amtool silence add`).
- [x] **Bước 4: `make alert-test`** gửi một alert `ManualTest` qua API của Alertmanager (chạy trong container).
- [x] **Bước 5: Chạy thật**: `make alert-test` → tin tới Telegram. **Kiểm link `127.0.0.1` bấm được** trên Telegram Desktop; nếu Telegram bỏ link thì đổi mẫu sang in URL dạng chữ và ghi vào notes. `alertmanager_notifications_failed_total{integration="telegram"}` = 0.
- [x] **Bước 6: Commit** `feat(monitoring): alert on failures through a dedicated Telegram bot`.

**Tiêu chí xong:** mọi rule có test bắn và không bắn; tin thật đã tới (hoặc ghi rõ đang chờ bot).

---

### Task 6: Ba dashboard; FE gửi và hiện mã yêu cầu

**Files:** Create `deploy/monitoring/grafana/{provisioning/dashboards/hub.yaml,dashboards/*.json}`, `web/src/hub/auth/requestId.ts` · Modify `web/src/hub/auth/{api,session,problem}.ts`, `web/src/modules/trading/KillSwitchPanel.tsx` · Test `tools/hub_tools/tests/unit/test_dashboards.py`, `web/tests/…`

- **`hub-request`** (đích của link cảnh báo): biến text `request_id`, `trace_id`. Panel: log mọi service `{service_name=~".+"} |= "$request_id"` theo thời gian tăng dần; bảng trace `{ span.hub.request_id = "$request_id" }`; panel trace theo `$trace_id`.
- **`hub-trading-worker`**: worker sống (`up`), tuổi lần sync cuối, activity lỗi theo `activity_type` (`temporal_activity_execution_failed`), độ trễ activity p95, log `level=~"warning|error|critical"`, RSS.
- **`hub-overview`**: `up` từng service, request/s, tỉ lệ 5xx, p95 theo service, 401/403/đăng nhập bị chặn/refresh dùng lại (§3.4), thông báo lỗi theo kênh, alert đang bắn, RSS từng process.
- Dùng skill `dataviz` trước khi chọn loại biểu đồ và màu. Tên panel tiếng Việt.
- **FE:** `newRequestId(): string` (`crypto.randomUUID()`); `apiFetch` và `postAuth` gửi `X-Request-Id`, **mỗi lần gửi một id mới** (kể cả lần thử lại sau 401). `ProblemError.requestId: string | null`, lấy từ body, không có thì từ header. `KillSwitchPanel` hiện "Mã yêu cầu: …" dưới thông báo lỗi.

- [x] **Bước 1: Test đỏ:** dashboard: JSON hợp lệ, `uid` đúng ba tên trên, mọi panel dùng datasource uid đã provision, mọi tên metric `hub_*` có trong `hub_common`/service; link trong rule (Task 5) trỏ tới `uid` có thật và biến có thật. FE: `sends a fresh X-Request-Id on every attempt`, `keeps the request id of a problem response`, `falls back to the response header for a non-JSON error`, `shows the request id when the kill switch fails`.
- [x] **Bước 2:** code tới khi xanh; `make web-check`.
- [x] **Bước 3: Chạy thật:** mở ba dashboard trên stack thật, chụp ảnh vào `docs/notes/p5/`; không panel nào "No data" ngoài panel lỗi. Từ một dòng log bấm sang trace, và từ span bấm về log.
- [x] **Bước 4: Commit** `feat(monitoring): add dashboards and show request ids in the Hub`.

---

### Task 7: Nghiệm thu: làm `trading-worker` lỗi → cảnh báo → log và trace

**Files:** Create `deploy/compose/obs-smoke.yaml`, `deploy/monitoring/alertmanager/alertmanager.smoke.yaml`, `services/trading/tests/support/bybit_server.py`, `services/trading/tests/smoke/test_observability.py`, `services/trading/tests/unit/test_bybit_server.py` · Modify `Makefile`, `.github/workflows/ci.yml`, `test_ci_workflow.py`, `docs/learn/harness.md`, ADR-004

**Vì sao cần stack riêng:** key testnet hiện bị từ chối nên worker thật dừng ở preflight, và DB dev đang có một kill switch thật chưa xử lý xong. Cho worker chạy với sàn giả trên DB dev sẽ ghi "tài khoản sạch" giả và mở khoá release. Vì vậy smoke chạy ở Compose project khác (`COMPOSE_PROJECT_NAME=personal-hub-obs`, volume riêng). Hai project dùng chung cổng và subnet nên phải `make down` stack dev trước; `make obs-up` dừng với thông báo rõ nếu stack dev còn chạy.

**`bybit_server.py`** (stdlib `http.server`, chạy bằng image `personal-hub-trading:dev`, mount từ `tests/`): chế độ `ok` trả danh sách rỗng hợp lệ cho `position/list`, `order/realtime`, `order/history`, `position/closed-pnl`, `order/cancel-all`, số dư giả cho `wallet-balance`, và fixture có sẵn cho `market/*` (kline rỗng để không sinh tín hiệu). Chế độ `fail`: mọi path `/v5/` trả HTTP 500. Điều khiển: `POST /__mode`. **`/v5/order/create` luôn trả 500 và được đếm**; `GET /__calls` cho số đếm. Cùng process nhận `POST /bot<token>/sendMessage` (trả `{"ok": true, "result": {…}}`) và `GET /__messages`.

**`obs-smoke.yaml`**: đặt `HUB_TRADING_BYBIT_BASE_URL` của `trading-worker` tới máy giả, đổi nguồn hai secret Bybit và hai secret Telegram sang file giả trong `var/obs-smoke/` (tạo bởi `make obs-up`), mật khẩu Grafana cố định. `alertmanager.smoke.yaml` chỉ khác bản thật ở `global.telegram_api_url`; có test so hai file.

**Lệnh:** `make obs-up` · `make obs-smoke` (Telegram giả) · `make obs-smoke via=telegram` (Alertmanager dùng cấu hình thật và `var/secrets`) · `make obs-down`. `make smoke` phải `--ignore` file test này.

- [x] **Bước 1: Test đỏ:** `test_bybit_server.py` chạy contract tối thiểu: `BybitExchange` thật đọc được mọi câu trả lời chế độ `ok`; chế độ `fail` → `ExchangeUnavailable`; `order/create` bị từ chối và được đếm.
- [x] **Bước 2: Smoke, kịch bản chính** (spec §9 P5):
```python
async def test_failing_worker_alerts_with_a_link_to_its_logs_and_trace(stack, via) -> None:
    # 1. sàn giả ở chế độ `ok`; chờ `up{service="trading-worker"} == 1` và một lần sync thành công
    # 2. chuyển sang `fail`; request_id = uuid4()
    # 3. POST /api/trading/v1/kill-switch qua gateway với X-Request-Id: request_id → 202, header trả lại đúng id
    # 4. trong 120 s: có tin Telegram chứa request_id và link hub-request
    #    (via=telegram: alert ở Alertmanager API có request_id, notifications_total{telegram} tăng, failed_total = 0)
    # 5. lấy request_id và trace_id TỪ LINK, không dùng biến ở bước 2; so lại phải bằng nhau
    # 6. qua API của Grafana (datasource proxy):
    #    Loki: log có request_id này từ cả `trading` và `trading-worker`; có dòng activity_failed của kill_cancel_all
    #    Tempo: trace_id này có span của gateway, trading, trading-worker; span RunActivity:kill_cancel_all là ERROR
    # 7. số lần gọi order/create == 0
async def test_killed_worker_raises_target_down_and_resolves(stack) -> None:
    # docker kill trading-worker → TargetDown trong 150 s → start lại → tin resolved
async def test_crash_at_startup_is_reported(stack) -> None:
    # khởi động worker khi sàn giả đang `fail` → preflight lỗi → alert `process_crashed`
async def test_stored_logs_and_traces_hold_no_secret(stack) -> None:
    # quét 1 giờ log Loki và mọi trace vừa tạo bằng history_secrets.leaks + các giá trị key/token GIẢ của smoke
```
Fixture `stack` đưa về trạng thái sạch trước mỗi test: sàn giả `ok`, worker đang chạy, chờ kill-switch workflow cũ kết thúc và một snapshot mới, rồi gọi `kill-switch/release` nếu đang halted. Không làm bước này thì lần chạy sau chỉ **nhập** vào workflow cũ (`USE_EXISTING`) và `request_id` mới không tới worker. Release tự động chỉ được phép ở project `personal-hub-obs` (fixture kiểm tên project, sai thì fail).

Thời hạn 120 s: activity thử 5 lần (chờ 1+2+4+8 s), rule chạy mỗi 15 s, `group_wait` 10 s.
- [x] **Bước 3:** code tới khi xanh; chạy `make obs-smoke` 3 lần liên tiếp. Phá thử: bỏ `ActivityContextInterceptor` khỏi `run_worker` → bước 4 FAIL (dán lỗi), rồi hoàn lại.
- [x] **Bước 4: Nghiệm thu với Khánh**: `make obs-smoke via=telegram`; Khánh bấm link trong tin trên máy tính, thấy log và trace. Ghi ảnh hoặc mô tả tin vào `progress.md`.
- [x] **Bước 5: `telegram-bot` với token mới**: `make up profile="web learning engine telegram observability"`, `make telegram-smoke`, duyệt trên điện thoại; log `telegram-bot` và `core` có cùng `request_id` cho lần bấm.
- [x] **Bước 6: Đo:** `docker stats --no-stream` toàn stack sau smoke và sau 30 phút chạy nền; container quan sát nào > 75% trần thì chia lại trong tổng 1536 MiB; `pg_stat_activity`. Cập nhật `harness.md` (đầu vào chọn VPS ở P6).
- [x] **Bước 7: CI:** sau `make e2e`: `make down`, `make obs-up`, `make obs-smoke`, và khi fail thì in 200 dòng log cuối của `trading-worker`, `alertmanager`, `loki`. `test_ci_workflow.py`: CI không bật profile `trading-worker` ngoài `obs-up`, và `obs-smoke.yaml` trỏ sàn tới host nội bộ, không phải `*.bybit.com`. Mục tiêu: cả job ≤ 25 phút (hiện 12–13 phút).
- [x] **Bước 8: Commit** `test: prove P5 acceptance from alert to log and trace`.

**Tiêu chí xong:** `make obs-smoke` xanh 3/3 và 1 lần `via=telegram`; stack dev và kill switch của nó không đổi (so nội dung dòng duy nhất của `trading.halt_state` và `trading.account_snapshot` trước và sau).

---

### Task 8: Review bảo mật, đóng phase

**Model:** Sonnet viết tài liệu; **Opus** qua `reviewer`.

- [x] **Bước 1:** `mkdir -p .claude/tmp && git diff main...HEAD > .claude/tmp/review.diff`; gọi `reviewer` với trọng tâm: 5 mục Review Focus; mọi nơi ghi attribute lên span; label có cardinality cao; cổng publish; hai secret mới; interceptor có thể đổi command của workflow không.
- [x] **Bước 2:** sửa mọi mục "nên sửa" (test đỏ trước); mục không sửa ghi lý do. Chạy `/code-review high`.
- [x] **Bước 3:** `/phase-close`: `docs/learn/p5.md` (sơ đồ log/trace/metric/cảnh báo; 5–10 đoạn `file:dòng`; contextvars, baggage, histogram, cardinality, sampling; lỗi thường gặp; thứ tự đọc), `docs/notes/p5/rulings.md`, `harness.md` mục P5, `CLAUDE.md` (dòng `make obs-*`; file vẫn ≤ 80 dòng), skill `/new-service` thêm bước khai log, metric, target.
- [x] **Bước 4:** hỏi Khánh trước khi push và trước khi merge PR. (PR #15, merge 23/12/2026.)

**Tiêu chí xong:** bảng Nghiệm thu P5 tick hết; CI xanh; Khánh đồng ý merge.

---

## Nghiệm thu P5 (đối chiếu spec §9, §3.4, §8, §12.1)

- [x] Cố ý làm `trading-worker` lỗi → nhận cảnh báo Telegram thật → từ link mở được log và trace cùng `X-Request-Id` (Task 7).
- [x] `X-Request-Id` và `traceparent` đi gateway → service → workflow → activity → log (Task 1, 2, 7).
- [x] Worker chết, worker crash lúc khởi động, sync đứng: mỗi trường hợp một cảnh báo (Task 5, 7).
- [x] Metric 401, 403, backoff, refresh dùng lại (Task 3).
- [x] Ba dashboard dựng lại được từ git (Task 6).
- [x] Cụm quan sát tắt thì ứng dụng vẫn chạy (Task 2, 4).
- [x] Không có bí mật trong log và trace đã lưu (Task 1, 2, 7).
- [x] Tổng `mem_limit` cụm quan sát = 1,5 GB, có số đo thật (Task 4, 7).
- [x] Replay mọi history cũ xanh, không sửa workflow (Task 1).
- [x] Không lệnh nào gửi tới Bybit trong P5 (Task 7 đếm trên máy giả).
- [x] Review `reviewer` (Opus) đã xử lý; CI xanh (run `51345554265`, `51350739159`); `docs/learn/p5.md` và `docs/notes/p5/` đủ (Task 8).

## Quyết định đã chốt cho P5

Khi làm task cứ theo bảng này, không hỏi lại.

| # | Quyết định | Vì sao |
|---|---|---|
| 1 | Loki 3.7.11, Tempo 3.1.2, Prometheus 3.17.0. | Khánh chốt 23/12/2026. Đúng spec; Grafana nối sẵn log ↔ trace. Tempo 3 chạy một process không cần Kafka. |
| 2 | Grafana 13.4.1, 3 dashboard trong git, cổng `127.0.0.1:13000`, có đăng nhập. | Khánh chốt. Spec §3.1: dashboard không public. |
| 3 | Alertmanager gửi thẳng Telegram bằng **bot riêng**. | Khánh chốt. Vẫn báo được khi `core` hoặc `telegram-bot` chết; ADR-011 giữ nguyên. |
| 4 | Tổng trần RAM 1,5 GB. | Khánh chốt. Trần ≥ 1,3 × số đo (bài học P3). |
| 5 | Log: stdout → driver `fluentd` → Collector. Không Docker socket, không gửi log bằng OTLP từ app. | Socket là quyền root trên host; file log không đọc được trên Docker Desktop; stdout giữ đúng 12-factor và `docker logs` vẫn dùng được. |
| 6 | `request_id` qua Temporal bằng OTel baggage của `TracingInterceptor`, không thêm trường vào input workflow. | Không sửa workflow, không cần `patched`, history cũ vẫn replay (đã thử 6/6). |
| 7 | `TracingInterceptor`, không phải `OpenTelemetryPlugin`. | Plugin còn thử nghiệm và span workflow chỉ hiện khi workflow kết thúc; lệnh chờ duyệt lâu sẽ không thấy gì. Đổi lại: span workflow dài 0 ms. |
| 8 | Metric bằng `prometheus-client`, trace bằng OTel. | Exporter Prometheus của OTel còn beta; kiểu kéo cho sẵn `up` để biết worker chết. |
| 9 | Workflow không có request gốc dùng `workflow_run_id` làm `request_id`. | Là UUID có sẵn, tất định, mọi dòng log của một lượt chạy tìm được bằng một id. |
| 10 | Gateway không tạo `X-Request-Id`; FE tạo, thiếu thì service đầu tiên tạo. | Traefik không có sẵn chức năng này, thêm plugin là thêm code bên thứ ba ở cửa vào. Lệch chữ với §3.1 ("Gateway … tạo `X-Request-Id`"), hành vi như từ P1. |
| 11 | Trace lấy mẫu 100%. | Một người dùng, lưu 7 ngày; mất đúng trace cần xem thì hỏng mục đích. |
| 12 | Cảnh báo lỗi gộp theo alert + service + activity; tin tiếp theo của cùng nhóm sau ≥ 30 phút; tối đa 5 lỗi mỗi tin. Alert "service chết" nhắc lại sau 4 giờ. | `sync` lỗi cả đêm là khoảng 2 tin mỗi giờ thay vì 60; lỗi loại khác vẫn báo ngay. |
| 13 | Nghiệm thu dùng Bybit giả trong `tests/` ở Compose project riêng. | Không đặt lệnh, không cần key, không đụng kill switch thật trên DB dev. |
| 14 | Link cảnh báo là `127.0.0.1`, mở trên máy đang chạy stack. | Dev chưa có URL public; P6 dùng SSH tunnel như Temporal UI. |
| 15 | Không làm ở P5: cAdvisor/node-exporter (cần Docker socket hoặc quyền host), metric Postgres, trace FE, "dead man's switch" ngoài máy. | Kịch bản §9 không cần; xét lại ở P6–P8 khi có VPS. |
| 16 | Mỗi lần push và merge đều hỏi Khánh. | Như P4. |

# Task 0: dependency, ADR, spec

- Bộ OTel có hai dòng phiên bản đi cùng nhau: ổn định `1.46.2` (sdk, exporter) và beta `0.67b2` (instrumentation). Nâng thì nâng cả hai cùng lúc.
- `temporalio[opentelemetry]` chỉ thêm extra, phiên bản SDK không đổi.
- Lockfile chỉ có thêm package; `protobuf`, `fastapi`, `httpx`, `sqlalchemy` giữ nguyên.
- Contract mới `application-stays-free-of-telemetry`: use case được log (`structlog`), không được đụng metric hay trace. Metric đặt ở adapter bọc ngoài.
- WATCH: `trading.domain.backtest` import `hub_common.temporal.time`. import-linter chỉ xét đúng module đó, nên nó phải tiếp tục không import gì thêm.

# ADR-017: Kho quan sát Loki + Tempo + Prometheus, log qua driver `fluentd`

- Trạng thái: chấp nhận (2026-12-23, P5 Task 0)

## Bối cảnh

Spec §9 P5: từ một cảnh báo phải mở được log và trace của đúng request. Máy dev là Docker Desktop trên WSL2; VPS chưa chọn,
RAM là ràng buộc chính (§8). Đã đo bằng container tạm ngày 23/12/2026 (số liệu ở `docs/plan-p5.md`, "Khảo sát").

## Quyết định

- **Kho:** Loki 3.7.11 (log, 7 ngày), Tempo 3.1.2 (trace, 7 ngày), Prometheus 3.17.0 (metric, 15 ngày), Grafana 13.4.1.
  Tổng `mem_limit` cả cụm, gồm Collector và Alertmanager: 1536 MiB.
- **Log:** service ghi JSON ra stdout, Docker logging driver `fluentd` đẩy sang OTel Collector rồi vào Loki.
- **Trace:** OpenTelemetry SDK, OTLP/HTTP tới Collector rồi Tempo. Lấy mẫu 100%.
- **Metric:** `prometheus-client`, Prometheus kéo `/metrics` ở cổng nội bộ.
- **Temporal:** `TracingInterceptor` của SDK; `request_id` đi trong baggage của nó, không thêm trường vào input workflow.
- Ứng dụng không phụ thuộc cụm này (G2): không `depends_on`, export là best-effort, profile Compose riêng `observability`.

## Hệ quả

- `docker logs` vẫn dùng được (Docker giữ bản cache cục bộ), service không biết gì về Loki.
- Container **chết trong lúc Collector đang tắt** thì phần log chưa gửi mất ở Loki. Dồn rất nhiều dòng trong một giây cũng
  mất một phần. Chấp nhận: log là để tra lỗi, sự thật nghiệp vụ nằm ở Postgres.
- Daemon Docker nối tới cổng publish ra host, nên `24224` phải mở, chỉ bind `127.0.0.1`.
- Span workflow của `TracingInterceptor` dài 0 ms; đổi lại nó hiện ngay, không đợi workflow kết thúc.
- `request_id`, `trace_id` không bao giờ là label index: mỗi giá trị là một chuỗi mới, làm nổ số chuỗi (cardinality).

## Phương án đã loại

- **Đọc file log hoặc Docker socket:** Docker Desktop không cho WSL đọc file log của container; socket là quyền root trên host.
- **Gửi log bằng OTLP từ app:** process crash thì mất đúng dòng cần nhất; stdout giữ cho service đơn giản.
- **Metric bằng OpenTelemetry:** exporter Prometheus còn beta (`0.67b2`); kiểu kéo cho sẵn `up` để biết worker chết.
- **`OpenTelemetryPlugin` của Temporal:** còn thử nghiệm; span workflow chỉ hiện khi workflow kết thúc, nên lệnh chờ duyệt
  lâu không thấy gì.
- **VictoriaMetrics/VictoriaLogs:** nhẹ hơn nhưng ngoài spec, nối log ↔ trace trong Grafana phải thêm plugin.
- **Jaeger:** không có liên kết sẵn hai chiều với Loki trong Grafana, thêm một UI nữa.
- **Promtail:** hết hỗ trợ từ 2/3/2026. **Alloy:** làm cùng việc với Collector nhưng riêng của Grafana.

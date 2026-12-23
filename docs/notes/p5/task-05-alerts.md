# Task 5: cảnh báo

## Trạng thái
Rule, Alertmanager, mẫu tin và runbook đã chạy thật với **máy nhận Telegram giả**. Chưa gửi tin qua Telegram thật: chờ token (bước 5).
Còn phải kiểm khi có token: tin tới máy, link `127.0.0.1` bấm được trên Telegram Desktop, `alertmanager_notifications_failed_total` = 0.

## Đo được với máy nhận giả
| Tình huống | Tin tới sau |
|---|---|
| `learning-worker` crash lúc khởi động | 22 giây |
| `learning-worker` bị dừng (`TargetDown`) | khoảng 85 giây |
| bật lại → "Đã hết" | 38 giây |
| `make alert-test` | 10 giây |

## Lưu ý
- Thiếu file secret, Compose chỉ cảnh báo, Docker tạo **thư mục của root** trùng tên file và Alertmanager vẫn "healthy". `hub_tools.alert_secrets`
  chặn việc này trong `make up`; gọi thẳng `docker compose up` thì không được chặn.
- Chỉ dòng log có trường `event` mới thành cảnh báo. Service mới không dùng `hub_common.log` thì lỗi của nó không được báo.
- Rule chưa trỏ được tới dashboard: ba dashboard có ở Task 6. Tới lúc đó link trong tin mở ra trang "not found" của Grafana.
- Link ghi cứng cổng 13000. Đổi `HUB_GRAFANA_PORT` thì sửa cả hai file rule.
- Đổi rule thì khởi động lại `loki` hoặc `prometheus`. RAM của Alertmanager đo được 28 MiB (trần 96).

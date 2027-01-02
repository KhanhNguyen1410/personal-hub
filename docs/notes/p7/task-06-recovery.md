# Task 6: workflow phục hồi

- **Đã làm:** `ops-worker` chạy hai workflow. `HealthCheckWorkflow` (Schedule `ops.health-check`, 60 giây) kiểm và mở
  `RecoverWorkflow` cho mỗi worker chết. `RecoverWorkflow` ghi sự cố, xin duyệt, gửi lệnh restart, kiểm lại, ghi kết quả.
- **Vì sao hai workflow:** lượt kiểm xong trong vài giây, còn phục hồi chờ người tới 1 giờ. Gộp lại thì overlap `SKIP` làm ngừng kiểm.
- **Kiểm:** `make test s=ops`; `make up profile="web learning engine trading ops ops-worker"`, `make seed-service-clients`.
- **Máy dev không có runner:** duyệt ở đó thì sự cố kết thúc `failed`, lần chạy ghi `runner-unavailable`. Đúng thiết kế.

## Một sự cố đi qua những trạng thái nào

| Chuyện xảy ra | Trạng thái cuối | Đóng khi nào |
|---|---|---|
| Duyệt, restart, worker nhận việc lại | `restarted` | ngay |
| Duyệt, nhưng worker đã tự sống, hoặc host từ chối rồi nó tự sống | `recovered` | ngay |
| Từ chối / để quá 1 giờ | `declined` / `expired` | worker sống lại, hoặc sau 6 giờ |
| Host bận 5 lần, restart hỏng, không hỏi duyệt được | `failed` | như trên |

## Dễ sai

- **Mất câu trả lời không có nghĩa là chưa restart.** `run_playbook` dùng `NO_RETRY`; sau đó chỉ kiểm worker có sống không.
- **Workflow id `ops.recover.<service>` là cái khoá.** Sau khi bị từ chối, workflow cố ý sống thêm 6 giờ để lượt kiểm sau không hỏi lại.
  Đóng nó sớm (terminate) là bị hỏi lại sau một phút.
- **Terminate workflow để lại sự cố đang mở.** Lần sau `OpenIncident` đóng nó thành `failed` rồi mới mở cái mới; không làm vậy thì
  unique index chặn mọi lần phục hồi sau.
- **Activity chạy lại đếm `misses` hai lần.** `CheckHealth(since=...)` nhận `scheduled_time` của activity: đã lưu trong lượt này thì
  trả lại, không đếm nữa.
- **Hai worker cùng chết, duyệt cùng lúc:** host chỉ nhận một kết nối và cắt cái thứ hai. `RunnerSocket` tự trả `busy` cho yêu cầu thứ
  hai, để nó được thử lại sau một phút.
- **`reason` chỉ nhận slug** (`[a-z0-9-]`), nên output của lệnh trên host không lọt vào DB.
- **Test có activity bị treo:** time-skipping server không nhảy giờ khi có activity đang chạy, chỉ chờ `result()` là mất đủ 200 giây
  thật. Phải `env.sleep(<timeout>)` song song. Test cùng kiểu ở `trading` đang chờ 60 giây thật.
- **Thêm `ops-worker` là thêm secret** `HUB_SERVICE_SECRET_OPS_WORKER`. Máy dev: `make setup`, `make up`, `make seed-service-clients`. Staging:
  Khánh chạy `make staging-secrets` trước khi merge (Task 12).

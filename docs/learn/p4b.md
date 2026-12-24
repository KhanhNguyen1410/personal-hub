# P4b: Trading giả lập trên giá công khai

## Task 0: vì sao thay được cả sàn mà không đụng workflow
- Port `Exchange` là chỗ cắt: workflow và use case chỉ biết Protocol, nên đổi "sàn thật" thành "tài khoản trong Postgres"
  là thêm một adapter. Đây là DIP dùng thật, không phải bài tập.
- Paper vẫn dùng **giá thật**: chỉ phần tiền và lệnh là giả. Backtest dùng giá cũ; paper dùng giá đang chạy.

## Task 1: đọc nến mà không tự lừa mình
- API nến trả cả nến **đang chạy** và không có cờ báo. Lấy nhầm nó thì `high`/`low` còn đổi: kết luận "chưa chạm SL" có
  thể sai chỉ vài giây sau.
- Hai đồng hồ (máy mình, sàn) không bao giờ khớp hẳn. Lấy giá trị thận trọng hơn thay vì tin một bên.
- Thiếu dữ liệu thì **báo lỗi**, không nội suy: "không biết" và "không chạm" là hai câu trả lời khác nhau.
- `contextmanager` (`_parsing`) gom việc đổi lỗi parse thành lỗi domain về một chỗ. JAVA≈: một lambda bọc try/catch.

## Task 2: một tài khoản trong Postgres
- `SELECT ... FOR UPDATE` trên **một dòng** (tài khoản) biến mọi lệnh thành xếp hàng. Rẻ vì mỗi phút chỉ có vài lệnh. JAVA≈:
  `@Lock(PESSIMISTIC_WRITE)`.
- **Không giữ khoá khi chờ mạng.** Một request giá treo 10 giây trong transaction là 10 giây kill switch không đóng được gì.
- "Đóng một lần" nằm ở `WHERE closed_at IS NULL` + đếm số dòng, không ở `if` trong Python.
- Contract test (LSP): cùng 13 bài cho `FakeExchange` và `PaperExchange`. Adapter mới qua được bộ này thì workflow dùng được.
- `async with` + `yield` giữa `try` là chỗ đặt ranh giới transaction. JAVA≈: `TransactionTemplate`.

## Task 3: quét SL/TP bằng nến
- **Thanh toán lười:** không có tiến trình riêng canh giá. Ai đọc tài khoản thì thanh toán trước, nên worker tắt 3 ngày rồi
  bật lại vẫn đóng đúng phút.
- Con trỏ `checked_until` là một offset (≈ consumer offset của Kafka): chỉ tăng sau khi xử lý xong, xử lý lại vô hại.
- **Property test** (hypothesis): phát biểu "quét từng đoạn = quét một lần" rồi để máy tìm phản ví dụ. JAVA≈: jqwik.
- Nến chỉ có open/high/low/close: chạm cả SL lẫn TP thì không biết cái nào trước, nên chọn kết quả xấu.

## Task 4: cache, dùng chung một lần gọi, bỏ code
- **Single flight:** nhiều request giống nhau cùng lúc chỉ gọi ra ngoài một lần. JAVA≈: `LoadingCache` của Caffeine, hoặc
  `ConcurrentHashMap<K, CompletableFuture<V>>`.
- **`asyncio.shield`:** request bị huỷ khi client đóng tab. Không che thì việc huỷ lan vào task chung và mọi người chờ cùng lỗi.
- Cache theo khoá do client chọn (`limit`) phải có chỗ xoá, nếu không là rò RAM.
- **Port trả công:** đổi cả "sàn" mà không sửa workflow, use case; 6/6 history cũ vẫn replay được.
- Test canh kiểu "source không chứa chuỗi X" thô nhưng rẻ, giữ cho code gửi lệnh không quay lại mà không ai để ý.

## Task 5: thư viện ngoài React
- Biểu đồ là object có vòng đời riêng: tạo trong `useEffect(..., [])`, dọn bằng hàm trả về. Dữ liệu mới đi qua effect khác. JAVA≈:
  `@PostConstruct` / `@PreDestroy`.
- `useRef` giữ giá trị qua các lần render mà không gây render lại; `useState` thì gây.
- `memo` + `useMemo`: trang render lại mỗi lần poll, nhưng biểu đồ chỉ cập nhật khi props thật sự đổi.
- `lazy import` theo route: trình duyệt chỉ tải thư viện khi mở trang. JAVA≈: `@Lazy`, nhưng cho cả file JS.
- `refetchInterval` của TanStack Query tự dừng khi tab ẩn, không cần tự viết `setInterval`.

## Task 6: chịu lỗi của nguồn giá
- **Kill switch không được phụ thuộc thứ nó có thể mất.** Muốn biết "đang giữ gì" thì hỏi DB của mình, không hỏi giá.
- **"Không rõ kết quả" chỉ dành cho lúc thật sự không rõ.** Lỗi trước khi ghi là từ chối; gộp hai loại là bắt người dùng gỡ tay.
- `asyncio.gather(..., return_exceptions=True)`: chờ mọi việc xong rồi mới xét lỗi. JAVA≈: `CompletableFuture.allOf` + `handle`.
- **Backoff dùng chung:** bị báo "gọi nhiều quá" thì cả process im lặng, không chỉ request vừa bị từ chối. JAVA≈: `RateLimiter` của
  Resilience4j đặt ở client, không đặt ở từng call site.
- Trước khi sửa lỗi "gọi nhiều quá", **đếm** xem mình gọi bao nhiêu. Ở đây thấp hơn giới hạn hàng trăm lần.
- Test có thư viện giả hành xử như thật (ném khi `update` nến cũ) tái hiện được lỗi sập mà ảnh chụp không thấy.

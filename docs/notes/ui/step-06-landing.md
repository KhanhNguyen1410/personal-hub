# Bước 6: Landing và nhân vật 3D

Ảnh: `docs/design/shots/step-6/`, đặt cạnh `landing-1.png`, `landing-2.png`, `landing-3.png` trong `docs/design/personal-hub-design/screenshots/`. Ảnh `3d` có nhân vật chạy bằng WebGL, ảnh `still` là bản giảm chuyển động.

## Đọc theo thứ tự này

1. `landing/src/content/profile.ts`: mọi chữ về Khánh. Muốn sửa nội dung thì sửa ở đây.
2. `landing/src/pages/index.astro`, rồi các file `.astro` trong `components/`.
3. `landing/src/components/HeroScene.tsx` và `start-hero.ts`: khi nào chạy 3D.
4. `landing/src/scene/mount.ts`: vòng vẽ và dọn dẹp.
5. `landing/src/scene/toon.ts`, `hero.ts`, `cape.ts`: nét mực, hình khối, áo choàng.

## Đoạn code chính

### 1. Ảnh trước, 3D sau
`start-hero.ts:11`

Ảnh nhân vật nằm sẵn trong HTML. Chỉ khi trình duyệt rảnh (`client:idle`), máy có WebGL, đủ RAM và người dùng không bật giảm chuyển động thì mới `import()` phần `three`. Vẽ xong khung đầu tiên mới ẩn ảnh, nên không có lúc nào trống.

`startHero` nhận `load` là một hàm. Test truyền hàm giả vào, nên kiểm được cả vòng đời mà không cần DOM hay WebGL. JAVA≈: truyền `Supplier` thay vì tự `new`.

### 2. Rời trang giữa lúc đang tải
`start-hero.ts:23`

`await load()` mất vài trăm mili giây. Trong lúc đó component có thể đã unmount, và khi ấy `running` còn `null` nên không ai gọi được `stop()`. Biến `left` chặn việc mount muộn.

### 3. Trả bộ nhớ GPU
`toon.ts:155`, `cape.ts:82`

Bộ gom rác không biết tới bộ đệm trên GPU, phải gọi `dispose()`. JAVA≈: `close()` của tài nguyên ngoài heap. Áo choàng tạo một ống viền mới mỗi khung hình, nên quên `dispose` là rò 60 lần mỗi giây.

### 4. Dừng vẽ khi không ai nhìn
`mount.ts:79`, `mount.ts:100`

`requestAnimationFrame` tự ngủ khi tab ẩn, nhưng không ngủ khi canvas đã cuộn khỏi màn hình. `IntersectionObserver` lo phần còn lại.

### 5. Nét mực truyện tranh
`toon.ts:41`, `toon.ts:54`

- **Bóng ba mức:** độ sáng tra vào một ảnh rộng ba điểm, không nội suy, nên mép bóng sắc.
- **Viền:** vẽ hình thêm một lần, phình ra theo pháp tuyến và chỉ vẽ mặt sau. Phần phình ló ra ở mép thành nét viền.

### 6. Chữ của cả bốn năng lực có trong HTML
`Powers.tsx:39`, `PowersSection.astro:24`

Ba khung mang `hidden` chứ không bị bỏ đi, nên máy tìm kiếm vẫn đọc được. Tắt JavaScript thì một khối `<noscript>` cho hiện cả bốn.

## Dễ sai

- `astro preview` của Astro 7 tự chạy nền khi do agent gọi, Playwright tưởng server chết. `web/playwright.visual.config.ts` dùng `vite preview`.
- Phông nhỏ hơn 4 kB bị Vite nhúng dạng `data:` và CSP của gateway chặn. `astro.config.mjs` đặt `assetsInlineLimit: 0`, có test giữ.
- CSS trong `.astro` chỉ áp cho HTML của chính file đó. Phần do React vẽ phải dùng `is:global`.
- Props của island bị chép vào thuộc tính HTML. Test "đủ chữ khi không có JavaScript" phải bỏ hết thẻ trước khi tìm, nếu không sẽ xanh giả.
- Sửa hình nhân vật thì phải xuất lại `images/hero.png`, nếu không lúc chuyển sang 3D sẽ giật.

## Cố ý khác design

| Design | Landing | Vì sao |
|---|---|---|
| "Khanh", "Bảy năm" | "Khánh", "Năm năm" | Đã chốt trong plan |
| `[email của bạn]` | Link GitHub | Không đưa email lên trang công khai |
| Ảnh PNG | WebP, đúng cỡ cần dùng | Nhẹ hơn nhiều |
| Vẽ liên tục | Dừng khi cuộn qua | Đỡ pin |
| Gốc có `still()`, `preserveDrawingBuffer` | Bỏ | Chỉ để xuất ảnh |

Chữ mô tả bốn năng lực giữ nguyên theo design, kể cả "một trợ lý trả lời dựa trên ghi chú" (chưa có, thẻ ghi "Đang xây").

## Đã làm gì, từng bước

1. Viết test cho HTML, vòng đời và cảnh 3D; chạy thấy đỏ vì chưa có module.
2. Chuyển `hero-scene.js` sang TypeScript, tách bốn file, giữ nguyên số đo. Bỏ `@react-three/fiber`.
3. Dựng năm phần của trang; chép phông và giấy phép; thay `og.png`, `CREDITS.md`.
4. Chụp ảnh có WebGL bằng CPU (SwiftShader): nhân vật 3D trùng với ảnh tĩnh, màu trên three 0.187 không lệch.
5. Sửa e2e landing, chạy cả bộ e2e, đo Lighthouse.

# Task 13: Landing Astro + cảnh 3D · Những điều cần lưu ý

Code: `landing/` · Gateway: router `landing` (`PathPrefix(/)`, priority 1) + `security-headers-landing`
Kiểm tra: `make web-check` (build Astro rồi chạy test trên `dist/`), `make up profile=web`

## Cần lưu ý
1. **Mọi chữ nằm trong HTML tĩnh** (`profile.ts` → `index.astro`); test đọc `dist/index.html` bỏ `<script>` mà vẫn thấy tên, giới thiệu, 3 khu vực. `npm test` chạy `astro build` trước nên chậm hơn test thường.
2. **Cổng 3D** (`scene-gate.ts`, hàm thuần): không WebGL, `prefers-reduced-motion`, hoặc `deviceMemory < 4` → giữ ảnh 2D. Safari/Firefox không báo `deviceMemory` nên được coi là đủ mạnh. `three` nằm trong chunk `lazy()`, nên máy bị chặn không tải nó.
3. **`script-src 'unsafe-inline'` ở CSP của landing**: Astro chèn script nội tuyến đánh thức island. Chấp nhận vì trang tĩnh, không form/cookie. Đổi khi Astro `security.csp` đủ dùng.
4. **Không dùng `@react-three/drei`** (plan có nhắc): cảnh chỉ cần primitive; bỏ đi để bundle nhỏ. JS tổng ≈ 1.2 MB (giới hạn 5 MB, test kiểm).
5. **Ảnh `fallback.webp`, `og.png` do script Pillow vẽ** (không commit script; chạy lại bằng `uv run --with pillow`). `og.png` là ảnh PNG thật nên crawler đọc được.
6. **Biome bỏ qua `*.astro`**: nó không hiểu biến frontmatter dùng trong template và báo sai "unused". `astro check` lo phần kiểu.
7. **`npm audit`: 4 lỗ hổng mức moderate trong `css-what`** (phụ thuộc gián tiếp của Astro, chỉ dùng lúc build, không vào bundle). Chưa sửa; theo dõi bản Astro mới.
8. **Domain trong `astro.config.mjs` (`site`) và `robots.txt`** đang là `https://localhost:8443`; đổi ở P6.
9. **Nội dung `profile.ts` là bản nháp**, đặt liên hệ qua GitHub; **không đưa email** vào trang công khai. Khánh sửa sau.
10. Nút "Vào Hub" ở góc phải dẫn tới `/hub/`.

## Lighthouse (mobile, một lần, Chrome for Testing 161, qua gateway)
Performance **99**, Accessibility **100**, SEO **100** (mục tiêu 80/90/90 — đạt). Lưu ý headless có thể đã giữ bản 2D, nên điểm Performance của bản 3D thật chưa đo.

## Chưa kiểm
- **Cảnh 3D chưa xem bằng mắt**: Chrome headless trong WSL không dựng được WebGL ở ảnh chụp (chỉ thấy ảnh 2D). Cần mở trình duyệt thật một lần để chỉnh camera, ánh sáng.

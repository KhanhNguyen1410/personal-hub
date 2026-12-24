# ADR-021: VPS tự kéo bản phát hành; bản phát hành là một image

- Trạng thái: chấp nhận (2026-12-23, P6 Task 0)

## Bối cảnh

Spec §8, §9: merge vào `main` thì staging tự cập nhật, rollback bằng một lệnh, migration chạy trước khi deploy. Repo công khai,
nên CI là nơi dễ bị tấn công nhất (action của bên thứ ba, PR từ fork).

## Quyết định

- CI build image, đăng lên GHCR và dừng ở đó. **GitHub không có quyền vào VPS.** Một systemd timer trên VPS hỏi bản mới mỗi 2 phút.
- **Bản phát hành là một image nhỏ** chứa các file deploy và digest của mọi image. Con trỏ `staging` chỉ dời sau khi mọi image đã
  lên đủ, nên VPS không bao giờ thấy bản thiếu. VPS chạy image theo **digest**, không theo tag.
- Trình tự trên VPS: kéo đủ image → giải mã bí mật vào `/run` → backup → migration → khởi động → kiểm health qua tên miền.
  Hỏng sau khi khởi động thì tự về bản trước và đánh dấu bản lỗi.
- **Không bao giờ chạy migration lùi.** Rollback chỉ đổi image, nên migration phải theo expand → contract (spec §12.2).
- Rollback bằng tay thì tạm dừng tự cập nhật; nếu không, 2 phút sau nó lại lên đúng bản lỗi.

## Hệ quả

- Lộ token của GitHub thì kẻ tấn công vẫn đăng được image xấu và VPS sẽ kéo về. Vì vậy quyền ghi package chỉ cấp cho job đăng,
  action ghim theo commit SHA, và `main` được bảo vệ.
- Deploy chậm hơn đẩy trực tiếp tối đa 2 phút.
- Migration xoá cột phải đi sau ít nhất một bản phát hành không còn dùng cột đó.

## Phương án đã loại

- **CI SSH vào VPS:** khoá SSH nằm ở GitHub, một action bị chiếm là mất cả máy chủ; và phải mở SSH ra internet.
- **Watchtower:** theo từng tag riêng lẻ, không biết thứ tự migration, không rollback cả bộ.
- **Kubernetes và Argo CD:** đúng mô hình này nhưng quá nặng cho một VPS 8 GB.

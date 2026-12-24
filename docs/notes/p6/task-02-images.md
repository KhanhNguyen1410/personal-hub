# Task 2: build, quét và đăng image

## Cách chạy
- PR: job `images-trial` build và quét 6 image, không có quyền đăng.
- Merge vào `main`: `check` → `images` (build, quét, đăng theo SHA) → `release` (ghi digest vào `personal-hub-release:<sha>`, rồi mới dời `:staging`).
- Image nằm ở `ghcr.io/khanhnguyen1410/personal-hub-<tên>`. Lần đầu GitHub có thể để riêng tư: vào từng package đổi sang công khai (Task 9).

## Lưu ý
- Thêm service có `build` trong Compose: thêm một dòng vào matrix `images-trial`, một dòng `outputs` của job `images`, và tên vào `IMAGES` (`hub_tools/release_manifest.py`). Quên chỗ nào thì `test_ci_workflow.py` đỏ.
- Trivy báo CRITICAL: nâng base image hoặc dependency trước. Chưa sửa được mới ghi vào `.trivyignore.yaml`, có lý do và ngày hết hạn; quá ngày thì `make test` đỏ, kể cả ở PR không liên quan.
- Danh sách lỗi của trivy cập nhật hằng ngày, nên `main` có thể đỏ ở `images` dù code không đổi. Staging khi đó giữ bản cũ.
- Token đăng image chỉ xuất hiện sau khi build và quét xong. Trivy đọc file `.tar`, không được đưa Docker socket.
- `release_manifest.py` chỉ dùng thư viện chuẩn: job chạy nó có quyền ghi package nên không cài gì thêm.
- Chạy lại một run cũ trên `main` không kéo `staging` lùi: bước cuối so SHA với đầu `main`.
- Docker Desktop: engine không thấy `127.0.0.1` của WSL. Muốn thử push vào registry tạm thì chạy registry với `--network host`.
- Action đã ghim theo SHA thì không tự nhận bản vá; muốn nâng phải sửa cả SHA lẫn comment phiên bản.

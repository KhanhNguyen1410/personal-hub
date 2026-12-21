// LEARN: báo cáo tiến độ là một artifact trên claude.ai. Không nhúng bằng iframe: CSP của Hub
// (`default-src 'self'`) chặn, và claude.ai cũng đòi đăng nhập riêng. Nên Hub chỉ dẫn link.
// WATCH: đây là ảnh chụp ngày 21/12/2026, không tự cập nhật; muốn mới thì yêu cầu Claude làm lại.
export const PROGRESS_REPORT_URL = "https://claude.ai/artifact/6CAj9fEEtVdH28pmxqRk3y";

export function ProgressPage() {
  return (
    <section>
      <h1>Tiến độ dự án</h1>
      <p>
        Báo cáo tiến độ, sơ đồ hệ thống và danh sách tính năng đã có (ảnh chụp ngày 21/12/2026).
        Trang này mở trên claude.ai và chỉ chủ tài khoản xem được.
      </p>
      <p>
        <a href={PROGRESS_REPORT_URL} target="_blank" rel="noopener noreferrer">
          Mở báo cáo
        </a>
      </p>
    </section>
  );
}

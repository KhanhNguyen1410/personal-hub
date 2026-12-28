import type { CandleInterval, Side, TradeStatus } from "./api";

export const STATUS_LABELS: Record<TradeStatus, string> = {
  awaiting_approval: "Chờ duyệt",
  placing: "Đang đặt lệnh",
  open: "Đang mở",
  closed: "Đã đóng",
  rejected_by_risk: "Bị chặn vì rủi ro",
  declined: "Không được duyệt",
  cancelled_stale: "Huỷ vì giá đã đi",
  failed: "Bị từ chối",
  unknown: "Không rõ, cần kiểm tra",
};

export const SIDE_LABELS: Record<Side, string> = { buy: "Long", sell: "Short" };

export const INTERVAL_LABELS: Record<CandleInterval, string> = {
  "1": "1m",
  "5": "5m",
  "15": "15m",
  "60": "1h",
  "240": "4h",
};

export const EVENT_LABELS: Record<string, string> = {
  signal: "Tín hiệu",
  risk: "Kiểm rủi ro",
  approval: "Duyệt",
  recheck: "Kiểm lại trước khi đặt",
  order: "Khớp lệnh giả lập",
  stop_loss_verified: "Đã thấy lệnh cắt lỗ",
  closed: "Đóng vị thế",
  alert: "Cảnh báo",
};

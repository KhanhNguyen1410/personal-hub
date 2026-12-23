import type { Side, TradeStatus } from "./api";

export const STATUS_LABELS: Record<TradeStatus, string> = {
  awaiting_approval: "Chờ duyệt",
  placing: "Đang đặt lệnh",
  open: "Đang mở",
  closed: "Đã đóng",
  rejected_by_risk: "Bị chặn vì rủi ro",
  declined: "Không được duyệt",
  cancelled_stale: "Huỷ vì giá đã đi",
  failed: "Sàn từ chối",
  unknown: "Không rõ, cần kiểm tra",
};

export const SIDE_LABELS: Record<Side, string> = { buy: "Mua", sell: "Bán" };

export const EVENT_LABELS: Record<string, string> = {
  signal: "Tín hiệu",
  risk: "Kiểm rủi ro",
  approval: "Duyệt",
  recheck: "Kiểm lại trước khi đặt",
  order: "Lệnh trên sàn",
  stop_loss_verified: "Đã thấy stop-loss",
  closed: "Đóng vị thế",
  alert: "Cảnh báo",
};

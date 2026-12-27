// WATCH: số tiền là chuỗi Decimal. Chỉ cắt/dời dấu chấm trên chuỗi, không đổi sang float.

export const NONE = "—";

// Phép chia cho đòn bẩy cho ra số lẻ vô hạn; quá 8 chữ số thì cắt, như sàn vẫn hiện.
const EXTRA_DECIMALS = /(\.\d{8})\d+$/;

/** "10000.50000000" -> "10000.5"; `null` -> "—". Digits past the eighth are cut, not rounded. */
export function amount(value: string | null): string {
  if (value === null) return NONE;
  return value.includes(".") ? value.replace(EXTRA_DECIMALS, "$1").replace(/\.?0+$/, "") : value;
}

const FRACTION = /^(-?)(\d+)(?:\.(\d*))?$/;
const PERCENT_SHIFT = 2;
const PERCENT_DECIMALS = 2;

/** "0.0123456" -> "1.23%": moves the decimal point; extra digits are cut, not rounded. */
export function percent(fraction: string): string {
  const match = FRACTION.exec(fraction);
  if (!match) return fraction;
  const [, sign = "", integer = "", decimals = ""] = match;
  const digits = decimals.padEnd(PERCENT_SHIFT + PERCENT_DECIMALS, "0");
  const whole = `${integer}${digits.slice(0, PERCENT_SHIFT)}`.replace(/^0+(?=\d)/, "");
  const rest = digits.slice(PERCENT_SHIFT, PERCENT_SHIFT + PERCENT_DECIMALS).replace(/0+$/, "");
  return `${sign}${whole}${rest ? `.${rest}` : ""}%`;
}

/** "+1.23", "-0.5", "0": the sign is written, so that a colour is never the only hint. */
export function signed(value: string | null): string {
  const text = amount(value);
  if (value === null || Number(text) === 0) return value === null ? text : "0";
  return text.startsWith("-") ? text : `+${text}`;
}

const ZONE = "Asia/Ho_Chi_Minh";
const MOMENT = new Intl.DateTimeFormat("vi-VN", {
  timeZone: ZONE,
  dateStyle: "short",
  timeStyle: "medium",
});
const CANDLE = new Intl.DateTimeFormat("vi-VN", {
  timeZone: ZONE,
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
  hourCycle: "h23",
});

export function when(iso: string): string {
  return MOMENT.format(new Date(iso));
}

/** "16:00 22/12", in Vietnam, as the axis of the chart reads. */
export function candleTime(iso: string): string {
  const parts = Object.fromEntries(
    CANDLE.formatToParts(new Date(iso)).map(({ type, value }) => [type, value]),
  );
  return `${parts.hour}:${parts.minute} ${parts.day}/${parts.month}`;
}

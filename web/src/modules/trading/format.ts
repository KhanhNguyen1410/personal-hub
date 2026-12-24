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

export function when(iso: string): string {
  return new Date(iso).toLocaleString("vi-VN");
}

// WATCH: số tiền là chuỗi Decimal. Chỉ cắt/dời dấu chấm trên chuỗi, không đổi sang float.

export const NONE = "—";

/** "10000.50000000" -> "10000.5"; `null` -> "—". */
export function amount(value: string | null): string {
  if (value === null) return NONE;
  return value.includes(".") ? value.replace(/\.?0+$/, "") : value;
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

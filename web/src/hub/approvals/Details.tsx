// The fields that learning and trading send today (`_approval_spec` in their workflows.py). A field
// that is not here is shown under its own name.
const FIELDS = new Map([
  ["date", "Ngày"],
  ["tasks", "Việc"],
  ["trade_id", "Mã lệnh"],
  ["symbol", "Cặp tiền"],
  ["side", "Chiều"],
  ["strategy", "Chiến lược"],
  ["entry", "Giá vào"],
  ["stop_loss", "Cắt lỗ"],
  ["take_profit", "Chốt lời"],
  ["qty", "Khối lượng"],
  ["risk", "Rủi ro (USDT)"],
]);
const NONE = "—";

/** `details` is free JSON: whatever comes, something readable comes out. */
function text(value: unknown): string {
  if (value === null || value === "") return NONE;
  if (typeof value === "string") return value;
  if (Array.isArray(value) && value.every((item) => typeof item === "string")) {
    return value.join(", ") || NONE;
  }
  return JSON.stringify(value);
}

export function Details({ details }: { details: Record<string, unknown> }) {
  const entries = Object.entries(details);
  if (entries.length === 0) return null;
  return (
    <dl className="approval__details">
      {entries.map(([key, value]) => (
        <div key={key}>
          <dt>{FIELDS.get(key) ?? key}</dt>
          <dd>{text(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

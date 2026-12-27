import { signed } from "./format";

/** A gain or a loss: its sign, and a colour that only repeats the sign. */
export function Money({ value }: { value: string | null }) {
  const text = signed(value);
  const tone = text.startsWith("+") ? "gain" : text.startsWith("-") ? "loss" : undefined;
  return (
    <span className="money" data-tone={tone}>
      {text}
    </span>
  );
}

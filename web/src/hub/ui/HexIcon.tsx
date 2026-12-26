/** A module's colour in the menu. `neutral` is for a service whose module names none, or has no UI. */
export type Tone = "home" | "sky" | "saffron" | "coral" | "neutral";

export function HexIcon({ tone }: { tone: Tone }) {
  return (
    <svg
      className="hex"
      data-tone={tone}
      width="18"
      height="20"
      viewBox="0 0 38 42"
      aria-hidden="true"
    >
      <path d="M19 3l15 9v18l-15 9-15-9V12z" stroke="var(--ink)" strokeWidth="4" />
    </svg>
  );
}

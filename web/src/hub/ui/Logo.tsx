/** The hub mark: a hexagon with a node joined to three others. Decoration, the name stands beside it. */
export function Logo() {
  return (
    <svg className="logo" width="28" height="31" viewBox="0 0 38 42" aria-hidden="true">
      <path
        d="M19 2l16 9.5v19L19 40 3 30.5v-19z"
        fill="var(--saffron)"
        stroke="var(--ink)"
        strokeWidth="3"
      />
      <g stroke="var(--ink)" strokeWidth="3" fill="var(--ink)">
        <path d="M19 21V12M19 21l8 5M19 21l-8 5" />
        <circle cx="19" cy="21" r="3" />
        <circle cx="19" cy="11.5" r="2" />
        <circle cx="27.5" cy="26" r="2" />
        <circle cx="10.5" cy="26" r="2" />
      </g>
    </svg>
  );
}

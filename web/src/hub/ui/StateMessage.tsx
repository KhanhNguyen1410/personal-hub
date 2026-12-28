import type { ReactNode } from "react";

const ROLES = { loading: "status", error: "alert", empty: undefined } as const;

/** The three things a page says when it has no data to show; screen readers hear the first two. */
export function StateMessage(props: { kind: keyof typeof ROLES; children: ReactNode }) {
  return (
    <p role={ROLES[props.kind]} className={`state state--${props.kind}`}>
      {props.children}
    </p>
  );
}

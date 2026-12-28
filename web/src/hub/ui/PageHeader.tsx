import type { ReactNode } from "react";

/** `note` stands beside the title, `actions` at the far end of the row. */
export function PageHeader(props: { title: string; note?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div className="page-header__title">
        <h1>{props.title}</h1>
        {props.note}
      </div>
      {props.actions}
    </header>
  );
}

import { type ReactNode, useId } from "react";

/** A titled part of a page; its title names the region for screen readers. */
export function Section(props: { title: string; note?: ReactNode; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="section">
      <div className="section__head">
        <h2 id={id}>{props.title}</h2>
        {props.note && <span className="section__note">{props.note}</span>}
      </div>
      {props.children}
    </section>
  );
}

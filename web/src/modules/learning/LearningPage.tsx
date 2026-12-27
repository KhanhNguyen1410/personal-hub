import type { ReactNode } from "react";
import { ServiceTabs } from "../../hub/registry/ServiceTabs";
import { PageHeader } from "../../hub/ui/PageHeader";

/** The frame every Learning page shares: title, then the tabs. */
export function LearningPage(props: { actions?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <PageHeader title="Learning" actions={props.actions} />
      <ServiceTabs service="learning" />
      {props.children}
    </section>
  );
}

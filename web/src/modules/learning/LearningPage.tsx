import type { ReactNode } from "react";
import { ServiceTabs } from "../../hub/registry/ServiceTabs";
import { PageHeader } from "../../hub/ui/PageHeader";

/** The frame every Learning page shares: title, then the tabs. */
export function LearningPage({ children }: { children: ReactNode }) {
  return (
    <section>
      <PageHeader title="Learning" />
      <ServiceTabs service="learning" />
      {children}
    </section>
  );
}

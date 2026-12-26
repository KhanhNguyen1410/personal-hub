import type { ReactNode } from "react";
import { ServiceTabs } from "../../hub/registry/ServiceTabs";
import { PageHeader } from "../../hub/ui/PageHeader";
import { PaperBadge } from "./PaperBadge";

/** The frame every Trading page shares. The badge is here so that no page can forget it. */
export function TradingPage({ children }: { children: ReactNode }) {
  return (
    <section>
      <PageHeader title="Trading" note={<PaperBadge />} />
      <ServiceTabs service="trading" />
      {children}
    </section>
  );
}

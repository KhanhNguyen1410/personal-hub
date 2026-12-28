import { NextDecision } from "../../hub/approvals/NextDecision";
import { modules } from "../../hub/modules";
import { useRegistry } from "../../hub/registry/useRegistry";
import { dayHeading, useDay } from "../../hub/time";
import { PageHeader } from "../../hub/ui/PageHeader";
import { ServiceTiles } from "./ServiceTiles";

export function OverviewPage() {
  const day = useDay(dayHeading);
  const registry = useRegistry();
  const registered = new Set(registry.data?.map((service) => service.name));
  return (
    <div className="overview">
      <PageHeader title={day} />
      <div className="overview__now">
        {/* Trang này không biết module nào có việc hôm nay: module nào khai `Today` thì hiện. */}
        {modules.map(({ name, Today }) => Today && registered.has(name) && <Today key={name} />)}
        <NextDecision />
      </div>
      <ServiceTiles services={registry.data ?? []} />
    </div>
  );
}

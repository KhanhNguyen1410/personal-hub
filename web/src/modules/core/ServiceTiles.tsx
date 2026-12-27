import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useApprovals } from "../../hub/approvals/api";
import engineArt from "../../hub/approvals/tile.webp";
import { modules } from "../../hub/modules";
import { menuTarget } from "../../hub/registry/paths";
import type { RegistryService } from "../../hub/registry/useRegistry";
import { HexIcon, type Tone } from "../../hub/ui/HexIcon";
import { Section } from "../../hub/ui/Section";
import { markStale } from "../../hub/ui/Stale";

const THIS_PAGE = "core";

interface TileProps {
  title: string;
  tone: Tone;
  art?: string;
  /** Where it leads, as the router has it; null for a service that does not answer. */
  to: string | null;
  children?: ReactNode;
}

function Tile({ title, tone, art, to, children }: TileProps) {
  const body = (
    <>
      <span className="tile__art">
        {art ? <img src={art} alt="" width="450" height="418" /> : <HexIcon tone={tone} />}
      </span>
      <span className="tile__title">{title}</span>
      <span>{children}</span>
    </>
  );
  if (to === null) return <div className="tile tile--down">{body}</div>;
  return (
    <Link to={to as "/"} className="tile" data-tone={tone}>
      {body}
    </Link>
  );
}

function ServiceTile({ service }: { service: RegistryService }) {
  const module = modules.find((candidate) => candidate.name === service.name);
  const down = service.status === "unavailable";
  const Status = module?.tile?.Status;
  return (
    <Tile
      title={service.title}
      tone={module?.tone ?? "neutral"}
      art={module?.tile?.art}
      to={down ? null : menuTarget(service)}
    >
      {down ? "Không phản hồi" : Status && <Status />}
    </Tile>
  );
}

function EngineTile() {
  const pending = useApprovals("pending");
  return (
    <Tile title="Auto engine" tone="coral" art={engineArt} to="/engine">
      {pending.data &&
        markStale(
          pending.data.length > 0 ? `${pending.data.length} chờ duyệt` : "Không có gì chờ duyệt",
          pending.isError,
        )}
      {pending.isError && !pending.data && "Không đọc được số liệu"}
    </Tile>
  );
}

export function ServiceTiles({ services }: { services: RegistryService[] }) {
  return (
    <Section title="Dịch vụ">
      <div className="tiles">
        {services
          .filter((service) => service.name !== THIS_PAGE)
          .map((service) => (
            <ServiceTile key={service.name} service={service} />
          ))}
        <EngineTile />
      </div>
    </Section>
  );
}

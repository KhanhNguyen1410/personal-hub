import { createRoute } from "@tanstack/react-router";
import type { HubModule } from "../../hub/modules";
import { OverviewPage } from "./OverviewPage";

const coreModule: HubModule = {
  name: "core",
  routes: (parent) => [
    createRoute({ getParentRoute: () => parent, path: "/core", component: OverviewPage }),
  ],
};

export default coreModule;

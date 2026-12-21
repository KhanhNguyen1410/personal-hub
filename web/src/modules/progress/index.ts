import { createRoute } from "@tanstack/react-router";
import type { HubModule } from "../../hub/modules";
import { ProgressPage } from "./ProgressPage";

const progressModule: HubModule = {
  name: "progress",
  routes: (parent) => [
    createRoute({ getParentRoute: () => parent, path: "/progress", component: ProgressPage }),
  ],
};

export default progressModule;

import { createRoute } from "@tanstack/react-router";
import type { HubModule } from "../../hub/modules";
import { AccountPage } from "./AccountPage";
import { JournalPage } from "./JournalPage";

const tradingModule: HubModule = {
  name: "trading",
  routes: (parent) => [
    createRoute({ getParentRoute: () => parent, path: "/trading/journal", component: JournalPage }),
    createRoute({ getParentRoute: () => parent, path: "/trading/account", component: AccountPage }),
  ],
};

export default tradingModule;

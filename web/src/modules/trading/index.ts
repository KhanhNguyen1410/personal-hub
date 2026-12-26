import "./trading.css";
import { createRoute, lazyRouteComponent } from "@tanstack/react-router";
import type { HubModule } from "../../hub/modules";
import { AccountPage } from "./AccountPage";
import { JournalPage } from "./JournalPage";

const tradingModule: HubModule = {
  name: "trading",
  tone: "saffron",
  routes: (parent) => [
    createRoute({
      getParentRoute: () => parent,
      path: "/trading/chart",
      // Tải khi mở trang: thư viện biểu đồ không nằm trong gói chính của Hub.
      component: lazyRouteComponent(() => import("./ChartPage"), "ChartPage"),
    }),
    createRoute({ getParentRoute: () => parent, path: "/trading/journal", component: JournalPage }),
    createRoute({ getParentRoute: () => parent, path: "/trading/account", component: AccountPage }),
  ],
};

export default tradingModule;

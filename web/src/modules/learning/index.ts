import { createRoute } from "@tanstack/react-router";
import type { HubModule } from "../../hub/modules";
import { KanbanPage } from "./KanbanPage";
import { TaskPage } from "./TaskPage";

const learningModule: HubModule = {
  name: "learning",
  routes: (parent) => [
    createRoute({ getParentRoute: () => parent, path: "/learning/tasks", component: KanbanPage }),
    createRoute({
      getParentRoute: () => parent,
      path: "/learning/tasks/$taskId",
      component: TaskPage,
    }),
  ],
};

export default learningModule;

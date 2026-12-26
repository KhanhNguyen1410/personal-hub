import "./learning.css";
import { createRoute } from "@tanstack/react-router";
import type { HubModule } from "../../hub/modules";
import { DocumentsPage } from "./DocumentsPage";
import { KanbanPage } from "./KanbanPage";
import { NotePage } from "./NotePage";
import { NotesPage } from "./NotesPage";
import { TaskPage } from "./TaskPage";

const learningModule: HubModule = {
  name: "learning",
  tone: "sky",
  routes: (parent) => [
    createRoute({ getParentRoute: () => parent, path: "/learning/tasks", component: KanbanPage }),
    createRoute({
      getParentRoute: () => parent,
      path: "/learning/tasks/$taskId",
      component: TaskPage,
    }),
    createRoute({ getParentRoute: () => parent, path: "/learning/notes", component: NotesPage }),
    createRoute({ getParentRoute: () => parent, path: "/learning/notes/new", component: NotePage }),
    createRoute({
      getParentRoute: () => parent,
      path: "/learning/notes/$noteId",
      component: NotePage,
    }),
    createRoute({
      getParentRoute: () => parent,
      path: "/learning/documents",
      component: DocumentsPage,
    }),
  ],
};

export default learningModule;

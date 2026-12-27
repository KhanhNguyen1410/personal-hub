import { markStale } from "../../hub/ui/Stale";
import { useOpenTasks } from "./openTasks";

export function TileStatus() {
  const open = useOpenTasks();
  if (open.data) {
    const doing = open.data.filter((task) => task.status === "doing").length;
    return markStale(`${doing} việc đang làm`, open.isError);
  }
  return open.isError ? "Không đọc được số liệu" : "Đang tải…";
}

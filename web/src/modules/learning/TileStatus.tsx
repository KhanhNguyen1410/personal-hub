import { useOpenTasks } from "./openTasks";

export function TileStatus() {
  const open = useOpenTasks();
  if (open.data)
    return `${open.data.filter((task) => task.status === "doing").length} việc đang làm`;
  return open.isError ? "Không đọc được số liệu" : "Đang tải…";
}

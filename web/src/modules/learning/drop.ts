import type { DropResult } from "@hello-pangea/dnd";
import type { QueryClient } from "@tanstack/react-query";
import { moveTask, type TaskStatus } from "./api";
import { type Column, columnKey, itemsOf, withItems } from "./board";
import { afterIdAt } from "./ordering";

export type DropOutcome = "ignored" | "moved" | "failed";

function moved(result: DropResult): boolean {
  const { source, destination } = result;
  return (
    destination !== null &&
    (destination.droppableId !== source.droppableId || destination.index !== source.index)
  );
}

/** Take the card out of its column and put it at `index` of the target (same column is fine). */
function applyLocally(client: QueryClient, result: DropResult, to: TaskStatus, index: number) {
  const from = result.source.droppableId as TaskStatus;
  const card = itemsOf(client.getQueryData<Column>(columnKey(from))).find(
    (task) => task.id === result.draggableId,
  );
  if (!card) return;
  client.setQueryData<Column>(columnKey(from), (old) =>
    withItems(
      old,
      itemsOf(old).filter((task) => task.id !== card.id),
    ),
  );
  client.setQueryData<Column>(columnKey(to), (old) => {
    const items = itemsOf(old).filter((task) => task.id !== card.id);
    items.splice(index, 0, { ...card, status: to });
    return withItems(old, items);
  });
}

/**
 * What happens when a card is dropped: the board changes at once, then the server is told.
 * LEARN: cập nhật cache trước (optimistic) để thẻ không giật về chỗ cũ trong lúc chờ mạng; nếu
 * server từ chối, tải lại cả hai cột để bảng khớp lại với sự thật.
 */
export async function dropCard(client: QueryClient, result: DropResult): Promise<DropOutcome> {
  if (!moved(result) || !result.destination) return "ignored";
  const from = result.source.droppableId as TaskStatus;
  const to = result.destination.droppableId as TaskStatus;
  const anchor = afterIdAt(
    itemsOf(client.getQueryData<Column>(columnKey(to))),
    result.destination.index,
    result.draggableId,
  );
  applyLocally(client, result, to, result.destination.index);
  try {
    await moveTask(result.draggableId, { status: to, after_id: anchor });
    return "moved";
  } catch {
    await Promise.all([
      client.invalidateQueries({ queryKey: columnKey(from) }),
      client.invalidateQueries({ queryKey: columnKey(to) }),
    ]);
    return "failed";
  }
}

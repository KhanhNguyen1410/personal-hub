import type { DropResult } from "@hello-pangea/dnd";
import type { QueryClient } from "@tanstack/react-query";
import { moveTask, type TaskStatus } from "./api";
import { type Column, columnKey, itemsOf, withItems } from "./board";
import { afterIdAt } from "./ordering";

export type DropOutcome = "ignored" | "moved" | "failed";

/** Put card `id` at `index` of column `to` (which may be the one it is in). */
export interface Move {
  id: string;
  from: TaskStatus;
  to: TaskStatus;
  index: number;
}

function applyLocally(client: QueryClient, { id, from, to, index }: Move) {
  const card = itemsOf(client.getQueryData<Column>(columnKey(from))).find((task) => task.id === id);
  if (!card) return;
  client.setQueryData<Column>(columnKey(from), (old) =>
    withItems(
      old,
      itemsOf(old).filter((task) => task.id !== id),
    ),
  );
  client.setQueryData<Column>(columnKey(to), (old) => {
    const items = itemsOf(old).filter((task) => task.id !== id);
    items.splice(index, 0, { ...card, status: to });
    return withItems(old, items);
  });
}

/**
 * Move a card, by drag or by its button: the board changes at once, then the server is told.
 * LEARN: cập nhật cache trước (optimistic) để thẻ không giật về chỗ cũ trong lúc chờ mạng; nếu
 * server từ chối, tải lại cả hai cột để bảng khớp lại với sự thật.
 */
export async function moveCard(client: QueryClient, move: Move): Promise<DropOutcome> {
  const { id, from, to, index } = move;
  const anchor = afterIdAt(itemsOf(client.getQueryData<Column>(columnKey(to))), index, id);
  applyLocally(client, move);
  try {
    await moveTask(id, { status: to, after_id: anchor });
    return "moved";
  } catch {
    await Promise.all([
      client.invalidateQueries({ queryKey: columnKey(from) }),
      client.invalidateQueries({ queryKey: columnKey(to) }),
    ]);
    return "failed";
  }
}

/** What the drag library reports, as a move; nothing when the card was dropped where it was. */
export async function dropCard(client: QueryClient, result: DropResult): Promise<DropOutcome> {
  const { source, destination } = result;
  if (
    !destination ||
    (destination.droppableId === source.droppableId && destination.index === source.index)
  ) {
    return "ignored";
  }
  return moveCard(client, {
    id: result.draggableId,
    from: source.droppableId as TaskStatus,
    to: destination.droppableId as TaskStatus,
    index: destination.index,
  });
}

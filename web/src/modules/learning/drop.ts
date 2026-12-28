import type { DropResult } from "@hello-pangea/dnd";
import type { QueryClient } from "@tanstack/react-query";
import { moveTask, type TaskStatus } from "./api";
import { type Column, columnKey, itemsOf, tasksKey, withoutTask, withTask } from "./board";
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
  // WATCH: lượt tải đang chạy dở mang dữ liệu cũ, về sau sẽ ghi đè thay đổi này, nên huỷ nó trước.
  // Không `await`: việc huỷ có hiệu lực ngay, và thẻ vừa thả phải đổi chỗ liền, nếu không nó giật về.
  void client.cancelQueries({ queryKey: columnKey(from) });
  void client.cancelQueries({ queryKey: columnKey(to) });
  client.setQueryData<Column>(columnKey(from), (old) => old && withoutTask(old, id));
  // A column that is not loaded stays so: one card in it would pass for all of them.
  client.setQueryData<Column>(
    columnKey(to),
    (old) => old && withTask(withoutTask(old, id), { ...card, status: to }, index),
  );
}

/**
 * Move a card, by drag or by its button: the board changes at once, then the server is told.
 * LEARN: cập nhật cache trước (optimistic) để thẻ không giật về chỗ cũ trong lúc chờ mạng. Xong thì tải
 * lại dù thành công hay không, để bảng khớp với sự thật và bù cho các lượt tải vừa bị huỷ.
 */
export async function moveCard(client: QueryClient, move: Move): Promise<DropOutcome> {
  const { id, to, index } = move;
  const anchor = afterIdAt(itemsOf(client.getQueryData<Column>(columnKey(to))), index, id);
  applyLocally(client, move);
  try {
    await moveTask(id, { status: to, after_id: anchor });
  } catch {
    await client.invalidateQueries({ queryKey: tasksKey });
    return "failed";
  }
  void client.invalidateQueries({ queryKey: tasksKey });
  return "moved";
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

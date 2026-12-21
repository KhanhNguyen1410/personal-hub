import type { Task } from "./api";

/**
 * The card a dropped card must go right after, or null for the top of the column.
 *
 * `column` is the target column as it is before the drop and `index` is where the card lands in
 * the column once it has been taken out of it (what the drag library reports). Taking the dragged
 * card out first matters when it moves down inside its own column.
 */
export function afterIdAt(column: Task[], index: number, draggedId: string): string | null {
  const others = column.filter((task) => task.id !== draggedId);
  return index <= 0 ? null : (others[index - 1]?.id ?? null);
}

import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { listTasks, moveTask, type Task, type TaskStatus } from "./api";

const tasksKey = ["learning", "tasks"] as const;
const openKey = [...tasksKey, "open"] as const;

async function wholeColumn(status: TaskStatus): Promise<Task[]> {
  const tasks: Task[] = [];
  let cursor: string | null = null;
  do {
    const page = await listTasks(status, cursor);
    tasks.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor !== null);
  return tasks;
}

// LEARN: phần "Việc hôm nay" và ô Learning cùng gọi hook này. React Query gộp theo queryKey nên chỉ
// có một lượt tải và một bản dữ liệu; sửa cache một chỗ thì cả hai nơi cùng đổi.
/** Every task that is not done, whatever its page, in the order of the board. */
export function useOpenTasks() {
  return useQuery({
    queryKey: openKey,
    queryFn: async () => (await Promise.all([wholeColumn("doing"), wholeColumn("todo")])).flat(),
  });
}

/** A task finished on this page, and the cards that stood above it, nearest first. */
export interface Finished {
  task: Task;
  above: string[];
}

export function cardsAbove(open: Task[], task: Task): string[] {
  const column = open.filter((other) => other.status === task.status).map((other) => other.id);
  return column.slice(0, column.indexOf(task.id)).reverse();
}

// WATCH: thẻ đứng trên có thể đã xong hoặc đã sang cột khác từ lúc đó, và server từ chối `after_id`
// không còn trong cột. Lấy thẻ gần nhất vẫn còn; không còn thẻ nào thì lên đầu cột.
function anchorFor({ task, above }: Finished, open: Task[]): string | null {
  const column = new Set(
    open.filter((other) => other.status === task.status).map((other) => other.id),
  );
  return above.find((id) => column.has(id)) ?? null;
}

const openTasks = (client: QueryClient) => client.getQueryData<Task[]>(openKey) ?? [];

function setOpen(client: QueryClient, task: Task, isOpen: boolean): void {
  client.setQueryData<Task[]>(openKey, (old = []) => {
    const others = old.filter((other) => other.id !== task.id);
    return isOpen ? [...others, task] : others;
  });
}

/** The tasks finished here (kept so that they can be undone). */
export function useFinished() {
  const [finished, setFinished] = useState<ReadonlyMap<string, Finished>>(new Map());
  const remember = (entry: Finished) =>
    setFinished((old) => new Map(old).set(entry.task.id, entry));
  return { finished, remember };
}

/**
 * Finish a task, or put it back. The list changes at once and changes back if the server refuses.
 * JAVA≈: onMutate / onError giống try / catch quanh lời gọi, chỉ khác là UI đã đổi từ trước.
 */
export function useToggleDone(remember: (entry: Finished) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ done, was }: { done: boolean; was: Finished }) =>
      moveTask(
        was.task.id,
        done
          ? { status: "done", after_id: null }
          : { status: was.task.status, after_id: anchorFor(was, openTasks(client)) },
      ),
    onMutate: async ({ done, was }) => {
      // WATCH: lượt tải đang chạy dở mang dữ liệu cũ, về sau sẽ ghi đè thay đổi này. Huỷ nó trước.
      await client.cancelQueries({ queryKey: openKey });
      if (done) remember(was);
      setOpen(client, was.task, !done);
    },
    onError: (_error, { done, was }) => setOpen(client, was.task, done),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: tasksKey });
    },
  });
}

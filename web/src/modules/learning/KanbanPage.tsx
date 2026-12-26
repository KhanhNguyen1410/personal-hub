import { DragDropContext, Draggable, Droppable } from "@hello-pangea/dnd";
import { type QueryClient, useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { createTask, listTasks, type Task, type TaskStatus } from "./api";
import { COLUMNS, type Column, columnKey, errorText, isOverdue, itemsOf, withItems } from "./board";
import { dropCard } from "./drop";
import { LearningPage } from "./LearningPage";

const MOVE_FAILED = "Không chuyển được, đã tải lại bảng.";
const ADD_FAILED = "Không thêm được task.";

function TaskCard({ task, index }: { task: Task; index: number }) {
  return (
    // WATCH: thư viện từ chối kéo từ mọi thẻ `<button>`, kể cả chính tay cầm (jsdom không bắt được,
    // chỉ trình duyệt thật mới lộ). Tay cầm là button để có tên và phím Space/Enter chuẩn, nên bật cờ này.
    <Draggable draggableId={task.id} index={index} disableInteractiveElementBlocking>
      {(provided) => (
        <li ref={provided.innerRef} {...provided.draggableProps} className="card">
          <button
            type="button"
            {...provided.dragHandleProps}
            aria-label={`Di chuyển ${task.title}`}
            className="card__handle"
          >
            ⠿
          </button>
          <div>
            <Link to={`/learning/tasks/${task.id}` as "/"}>{task.title}</Link>
            {task.due_date && (
              <small className="card__due">
                Hạn {task.due_date}
                {isOverdue(task) && <strong className="card__overdue"> Quá hạn</strong>}
              </small>
            )}
          </div>
        </li>
      )}
    </Draggable>
  );
}

function AddTask({ onFailure }: { onFailure: (message: string) => void }) {
  const client = useQueryClient();
  const [title, setTitle] = useState("");
  // Enter pressed twice before the first POST returns must not create two tasks.
  const sending = useRef(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim() || sending.current) return;
    sending.current = true;
    try {
      const created = await createTask({ title, status: "todo" });
      client.setQueryData<Column>(columnKey("todo"), (old) =>
        withItems(old, [created, ...itemsOf(old)]),
      );
      setTitle("");
    } catch (error) {
      onFailure(errorText(error, ADD_FAILED));
    } finally {
      sending.current = false;
    }
  }

  return (
    <form onSubmit={onSubmit}>
      <input
        aria-label="Thêm task"
        placeholder="Thêm task, Enter để lưu"
        value={title}
        onChange={(event) => setTitle(event.target.value)}
      />
    </form>
  );
}

function BoardColumn({
  status,
  title,
  onFailure,
}: {
  status: TaskStatus;
  title: string;
  onFailure: (message: string) => void;
}) {
  const query = useInfiniteQuery({
    queryKey: columnKey(status),
    queryFn: ({ pageParam }) => listTasks(status, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const tasks = itemsOf(query.data);
  const headingId = `column-${status}`;

  return (
    <section aria-labelledby={headingId} className="column">
      <h2 id={headingId}>{title}</h2>
      {status === "todo" && <AddTask onFailure={onFailure} />}
      {query.isError && <p role="alert">Không tải được cột này.</p>}
      <Droppable droppableId={status}>
        {(provided) => (
          <ul ref={provided.innerRef} {...provided.droppableProps} className="column__cards">
            {tasks.map((task, index) => (
              <TaskCard key={task.id} task={task} index={index} />
            ))}
            {provided.placeholder}
          </ul>
        )}
      </Droppable>
      {query.hasNextPage && (
        <button
          type="button"
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Tải thêm
        </button>
      )}
    </section>
  );
}

async function handleDrop(
  client: QueryClient,
  result: Parameters<typeof dropCard>[1],
  onFailure: (message: string | null) => void,
) {
  onFailure(null);
  if ((await dropCard(client, result)) === "failed") onFailure(MOVE_FAILED);
}

export function KanbanPage() {
  const client = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <LearningPage>
      {notice && <p role="alert">{notice}</p>}
      <DragDropContext onDragEnd={(result) => handleDrop(client, result, setNotice)}>
        <div className="board">
          {COLUMNS.map(({ status, title }) => (
            <BoardColumn key={status} status={status} title={title} onFailure={setNotice} />
          ))}
        </div>
      </DragDropContext>
    </LearningPage>
  );
}

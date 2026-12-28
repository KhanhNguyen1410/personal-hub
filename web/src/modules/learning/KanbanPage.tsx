import { DragDropContext, Draggable, Droppable } from "@hello-pangea/dnd";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, type RefObject, useEffect, useRef, useState } from "react";
import { useDay, vietnamDay } from "../../hub/time";
import { Button } from "../../hub/ui/Button";
import { StateMessage } from "../../hub/ui/StateMessage";
import { createTask, listTasks, type Task, type TaskStatus } from "./api";
import {
  COLUMNS,
  type Column,
  columnKey,
  dueText,
  errorText,
  isOverdue,
  itemsOf,
  NEXT_STEP,
  tasksKey,
  withTask,
} from "./board";
import { type DropOutcome, dropCard, moveCard } from "./drop";
import { LearningPage } from "./LearningPage";

const MOVE_FAILED = "Không chuyển được, đã tải lại bảng.";
const ADD_FAILED = "Không thêm được việc.";
const DOUBLE_CLICK_MS = 400;

/** What the columns and the cards share with the page. */
interface Board {
  day: string;
  /** A card is on its way: the others wait. */
  busy: boolean;
  /** Move a card one column on, by its button. */
  onAdvance: (task: Task, to: TaskStatus) => void;
  /** The card its button has just moved: it takes the focus where it lands. */
  landing: RefObject<string | null>;
  newTask: RefObject<HTMLInputElement | null>;
  onFailure: (message: string) => void;
}

function CardFoot({ task, board }: { task: Task; board: Board }) {
  const due = dueText(task, board.day);
  const next = NEXT_STEP[task.status];
  if (!due && !next) return null;
  return (
    <div className="card__foot">
      <span data-overdue={isOverdue(task, board.day)}>{due}</span>
      {next && (
        <Button
          variant="text"
          aria-disabled={board.busy}
          aria-label={`${next.label}: ${task.title}`}
          onClick={() => board.onAdvance(task, next.to)}
        >
          {next.label}
        </Button>
      )}
    </div>
  );
}

function TaskCard({ task, index, board }: { task: Task; index: number; board: Board }) {
  const title = useRef<HTMLAnchorElement>(null);
  const { landing } = board;
  // LEARN: sang cột khác là một component khác (cha khác), nên React huỷ thẻ cũ, dựng thẻ mới và
  // focus rơi về <body>. Người dùng bàn phím sẽ mất chỗ đứng, nên thẻ mới tự nhận lại focus.
  useEffect(() => {
    if (landing.current !== task.id) return;
    landing.current = null;
    title.current?.focus({ preventScroll: true });
  }, [landing, task.id]);

  return (
    // WATCH: thư viện từ chối kéo từ mọi thẻ `<button>`, kể cả chính tay cầm (jsdom không bắt được,
    // chỉ trình duyệt thật mới lộ). Tay cầm là button để có tên và phím Space/Enter chuẩn, nên bật cờ này.
    <Draggable draggableId={task.id} index={index} disableInteractiveElementBlocking>
      {(provided) => (
        <li ref={provided.innerRef} {...provided.draggableProps} className="card">
          <div className="card__head">
            <Link ref={title} to={`/learning/tasks/${task.id}` as "/"} className="card__title">
              {task.title}
            </Link>
            <button
              type="button"
              {...provided.dragHandleProps}
              aria-label={`Di chuyển ${task.title}`}
              className="card__handle"
            >
              ⠿
            </button>
          </div>
          <CardFoot task={task} board={board} />
        </li>
      )}
    </Draggable>
  );
}

function AddTask({ box, onFailure }: { box: Board["newTask"]; onFailure: Board["onFailure"] }) {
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
      void client.cancelQueries({ queryKey: columnKey("todo") });
      client.setQueryData<Column>(columnKey("todo"), (old) => old && withTask(old, created, 0));
      void client.invalidateQueries({ queryKey: tasksKey });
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
        ref={box}
        aria-label="Việc mới"
        placeholder="Việc mới, Enter để lưu"
        value={title}
        onChange={(event) => setTitle(event.target.value)}
      />
    </form>
  );
}

function BoardColumn(props: { status: TaskStatus; title: string; board: Board }) {
  const { status, title, board } = props;
  const query = useInfiniteQuery({
    queryKey: columnKey(status),
    queryFn: ({ pageParam }) => listTasks(status, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const tasks = itemsOf(query.data);
  const headingId = `column-${status}`;

  return (
    <section aria-labelledby={headingId} className="column" data-status={status}>
      <div className="column__head">
        <h2 id={headingId}>{title}</h2>
        {/* Còn trang chưa tải thì tổng số chưa biết: "50+", không hiện 50 như thể đã đủ. */}
        {query.data && <span>{`${tasks.length}${query.hasNextPage ? "+" : ""}`}</span>}
      </div>
      {status === "todo" && <AddTask box={board.newTask} onFailure={board.onFailure} />}
      {query.isPending && <StateMessage kind="loading">Đang tải…</StateMessage>}
      {query.isError && <StateMessage kind="error">Không tải được cột này.</StateMessage>}
      {query.data && tasks.length === 0 && (
        <StateMessage kind="empty">Không có việc nào ở đây.</StateMessage>
      )}
      <Droppable droppableId={status}>
        {(provided) => (
          <ul ref={provided.innerRef} {...provided.droppableProps} className="column__cards">
            {tasks.map((task, index) => (
              <TaskCard key={task.id} task={task} index={index} board={board} />
            ))}
            {provided.placeholder}
          </ul>
        )}
      </Droppable>
      {query.hasNextPage && (
        <Button disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
          Tải thêm
        </Button>
      )}
    </section>
  );
}

/**
 * WATCH: bấm "Bắt đầu" thì thẻ biến khỏi cột ngay và thẻ dưới trượt vào đúng chỗ con trỏ, nên cú bấm
 * thứ hai của một lần bấm đúp sẽ chuyển nhầm thẻ kia. Khoá cả bảng tới khi server trả lời, và ít nhất
 * bằng một lần bấm đúp.
 */
function useOneAtATime() {
  // The ref decides, at once; the state only tells the buttons.
  const locked = useRef(false);
  const [busy, setBusy] = useState(false);
  async function run(action: () => Promise<void>) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    const pause = new Promise((resolve) => setTimeout(resolve, DOUBLE_CLICK_MS));
    await Promise.all([action(), pause]);
    locked.current = false;
    setBusy(false);
  }
  return { busy, run };
}

export function KanbanPage() {
  const client = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const day = useDay(vietnamDay);
  const landing = useRef<string | null>(null);
  const newTask = useRef<HTMLInputElement>(null);
  const { busy, run } = useOneAtATime();

  async function report(moving: Promise<DropOutcome>) {
    setNotice(null);
    if ((await moving) === "failed") setNotice(MOVE_FAILED);
  }

  function onAdvance(task: Task, to: TaskStatus) {
    void run(() => {
      landing.current = task.id;
      return report(moveCard(client, { id: task.id, from: task.status, to, index: 0 }));
    });
  }

  const board: Board = { day, busy, onAdvance, landing, newTask, onFailure: setNotice };
  return (
    <LearningPage
      actions={
        <Button variant="primary" onClick={() => newTask.current?.focus()}>
          Thêm việc
        </Button>
      }
    >
      {notice && <StateMessage kind="error">{notice}</StateMessage>}
      <DragDropContext onDragEnd={(result) => report(dropCard(client, result))}>
        <div className="board">
          {COLUMNS.map(({ status, title }) => (
            <BoardColumn key={status} status={status} title={title} board={board} />
          ))}
        </div>
      </DragDropContext>
    </LearningPage>
  );
}

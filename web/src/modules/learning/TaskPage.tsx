import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "@tanstack/react-router";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ProblemError } from "../../hub/auth/problem";
import { Button } from "../../hub/ui/Button";
import { StateMessage } from "../../hub/ui/StateMessage";
import { deleteTask, getTask, type Task, updateTask } from "./api";
import { errorText, taskKey } from "./board";
import { LearningPage } from "./LearningPage";

const CONFLICT = "Việc đã được sửa ở nơi khác.";
const SAVE_FAILED = "Không lưu được.";
const DELETE_FAILED = "Không xoá được.";
const LOAD_FAILED = "Không tải được bản mới.";
const NOT_FOUND = "Không tìm thấy việc này.";
const CONFIRM_DELETE = "Xoá việc này?";
const VERSION_CONFLICT = "version-conflict";

interface Draft {
  title: string;
  description: string;
  due: string;
  /** The version the draft was loaded from: sent back so a stale save is refused. */
  version: number;
}

function draftOf(task: Task): Draft {
  return {
    title: task.title,
    description: task.description,
    due: task.due_date ?? "",
    version: task.version,
  };
}

/** Keyed by id: going from one task to another must start a fresh form, never reuse the old draft. */
export function TaskPage() {
  const { taskId } = useParams({ strict: false }) as { taskId: string };
  return <TaskEditor key={taskId} taskId={taskId} />;
}

function TaskEditor({ taskId }: { taskId: string }) {
  const client = useQueryClient();
  // WATCH: a ref, not state: a double click fires twice before React re-renders with `saving`.
  const saving = useRef(false);
  const navigate = useNavigate();
  const task = useQuery({ queryKey: taskKey(taskId), queryFn: () => getTask(taskId) });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [saved, setSaved] = useState(false);

  // Fill the form once; later refetches must not overwrite what the user is typing.
  useEffect(() => {
    if (task.data && draft === null) setDraft(draftOf(task.data));
  }, [task.data, draft]);

  // Only while there is nothing to edit: a reload that fails must not take the form away.
  if (task.isError && !draft) {
    const gone = task.error instanceof ProblemError && task.error.status === 404;
    return (
      <LearningPage>
        <StateMessage kind="error">
          {gone ? NOT_FOUND : errorText(task.error, "Không tải được việc.")}
        </StateMessage>
      </LearningPage>
    );
  }
  if (!draft) {
    return (
      <LearningPage>
        <StateMessage kind="loading">Đang tải…</StateMessage>
      </LearningPage>
    );
  }

  const current = draft;

  function change(patch: Partial<Draft>) {
    setDraft({ ...current, ...patch });
    setSaved(false);
  }

  async function onSave(event: FormEvent) {
    event.preventDefault();
    if (saving.current) return;
    saving.current = true;
    setMessage(null);
    try {
      const updated = await updateTask(taskId, {
        title: current.title,
        description: current.description,
        due_date: current.due || null,
        version: current.version,
      });
      client.setQueryData(taskKey(taskId), updated);
      void client.invalidateQueries({ queryKey: ["learning", "tasks"] });
      setDraft(draftOf(updated));
      setConflict(false);
      setSaved(true);
    } catch (error) {
      const stale = error instanceof ProblemError && error.slug === VERSION_CONFLICT;
      setConflict(stale);
      setMessage(stale ? CONFLICT : errorText(error, SAVE_FAILED));
    } finally {
      saving.current = false;
    }
  }

  async function onShowLatest() {
    try {
      const latest = await client.fetchQuery({
        queryKey: taskKey(taskId),
        queryFn: () => getTask(taskId),
        staleTime: 0,
      });
      setDraft(draftOf(latest));
      setConflict(false);
      setMessage(null);
    } catch (error) {
      setMessage(errorText(error, LOAD_FAILED));
    }
  }

  async function onDelete() {
    if (!window.confirm(CONFIRM_DELETE)) return;
    try {
      await deleteTask(taskId);
      await client.invalidateQueries({ queryKey: ["learning", "tasks"] });
      await navigate({ to: "/learning/tasks" as "/" });
    } catch (error) {
      setMessage(errorText(error, DELETE_FAILED));
    }
  }

  return (
    <LearningPage>
      <h2>Sửa việc</h2>
      {message && <StateMessage kind="error">{message}</StateMessage>}
      {conflict && <Button onClick={onShowLatest}>Xem bản mới</Button>}
      <form onSubmit={onSave} className="task-form">
        <label>
          Tiêu đề
          <input value={current.title} onChange={(e) => change({ title: e.target.value })} />
        </label>
        <label>
          Mô tả
          <textarea
            rows={8}
            value={current.description}
            onChange={(e) => change({ description: e.target.value })}
          />
        </label>
        <label>
          Hạn
          <input
            type="date"
            value={current.due}
            onChange={(e) => change({ due: e.target.value })}
          />
        </label>
        <div className="form-actions">
          <Button type="submit" variant="primary">
            Lưu
          </Button>
          <Button onClick={onDelete}>Xoá</Button>
          {saved && <span role="status">Đã lưu</span>}
        </div>
      </form>
    </LearningPage>
  );
}

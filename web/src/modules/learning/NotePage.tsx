import { useQueryClient } from "@tanstack/react-query";
import { Link, useBlocker, useNavigate, useParams } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { ProblemError } from "../../hub/auth/problem";
import { Button } from "../../hub/ui/Button";
import { StateMessage } from "../../hub/ui/StateMessage";
import { createNote, deleteNote, getNote, type Note, updateNote } from "./api";
import { errorText, noteKey, notesKey } from "./board";
import { LearningPage } from "./LearningPage";
import { NoteBody } from "./NoteBody";
import { noteErrorText, useNote } from "./useNote";

const CONFLICT = "Ghi chú đã được sửa ở nơi khác.";
const SAVE_FAILED = "Không lưu được.";
const LOAD_FAILED = "Không tải được bản mới.";
const DELETE_FAILED = "Không xoá được.";
const CONFIRM_DELETE = "Xoá ghi chú này?";
const CONFIRM_LEAVE = "Ghi chú chưa lưu. Rời trang và bỏ phần đã sửa?";
const VERSION_CONFLICT = "version-conflict";

interface Draft {
  title: string;
  body: string;
}

/** What the server has: the draft is "unsaved" while it differs from this. */
interface Saved extends Draft {
  /** `null` for a note that does not exist yet. */
  version: number | null;
}

const EMPTY: Saved = { title: "", body: "", version: null };

const savedOf = (note: Note): Saved => ({
  title: note.title,
  body: note.body,
  version: note.version,
});

/** Keyed by id: going from one note to another must start a fresh editor, never reuse the old draft. */
export function NotePage() {
  const { noteId } = useParams({ strict: false }) as { noteId?: string };
  return <NoteEditor key={noteId ?? "new"} noteId={noteId ?? null} />;
}

function NoteEditor({ noteId }: { noteId: string | null }) {
  const note = useNote(noteId);
  // WATCH: chỉ xét lỗi khi chưa có gì để sửa. Một lượt tải lại ngầm bị lỗi mà gỡ `Editor` ra thì phần
  // đang gõ mất theo.
  if (noteId !== null && !note.data) {
    return (
      <LearningPage>
        {note.isError ? (
          <StateMessage kind="error">{noteErrorText(note.error)}</StateMessage>
        ) : (
          <StateMessage kind="loading">Đang tải…</StateMessage>
        )}
      </LearningPage>
    );
  }
  return <Editor noteId={noteId} initial={note.data ? savedOf(note.data) : EMPTY} />;
}

function Editor({ noteId, initial }: { noteId: string | null; initial: Saved }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  // The editor mounts only once the note is loaded, so the draft is filled exactly once and a
  // background refetch can never overwrite what the user is typing.
  const [saved, setSaved] = useState<Saved>(initial);
  const [draft, setDraft] = useState<Draft>({ title: initial.title, body: initial.body });
  const [message, setMessage] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  const dirty = draft.title !== saved.title || draft.body !== saved.body;
  // WATCH: after create we navigate in the same tick as `setSaved`, before React re-renders, so the
  // blocker would still see the old `dirty`. A ref lets us switch it off synchronously.
  const guard = useRef(true);
  // WATCH: a ref, not state: a double click fires twice before React re-renders with `saving`.
  const saving = useRef(false);
  const dirtyNow = useRef(false);
  dirtyNow.current = dirty;
  const mustAsk = () => dirtyNow.current && guard.current;

  // LEARN: `useBlocker` chặn điều hướng trong SPA; `enableBeforeUnload` lo đóng tab / tải lại.
  useBlocker({
    shouldBlockFn: () => mustAsk() && !window.confirm(CONFIRM_LEAVE),
    enableBeforeUnload: mustAsk,
  });

  function change(patch: Partial<Draft>) {
    guard.current = true;
    setDraft({ ...draft, ...patch });
    setJustSaved(false);
  }

  async function onSave(event: FormEvent) {
    event.preventDefault();
    if (saving.current) return;
    saving.current = true;
    setMessage(null);
    try {
      const result =
        noteId === null || saved.version === null
          ? await createNote(draft)
          : await updateNote(noteId, { ...draft, version: saved.version });
      client.setQueryData(noteKey(result.id), result);
      void client.invalidateQueries({ queryKey: notesKey });
      setSaved(savedOf(result));
      setConflict(false);
      setJustSaved(true);
      if (noteId === null) {
        guard.current = false;
        await navigate({
          to: `/learning/notes/${result.id}` as "/",
          replace: true,
        });
      }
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
        queryKey: noteKey(noteId as string),
        queryFn: () => getNote(noteId as string),
        staleTime: 0,
      });
      setSaved(savedOf(latest));
      setDraft({ title: latest.title, body: latest.body });
      setConflict(false);
      setMessage(null);
    } catch (error) {
      setMessage(errorText(error, LOAD_FAILED));
    }
  }

  async function onDelete() {
    if (noteId === null || !window.confirm(CONFIRM_DELETE)) return;
    try {
      await deleteNote(noteId);
      guard.current = false;
      client.removeQueries({ queryKey: noteKey(noteId) });
      await client.invalidateQueries({ queryKey: notesKey });
      await navigate({ to: "/learning/notes" as "/" });
    } catch (error) {
      setMessage(errorText(error, DELETE_FAILED));
    }
  }

  return (
    <LearningPage>
      <h2>{noteId === null ? "Ghi chú mới" : "Sửa ghi chú"}</h2>
      {message && <StateMessage kind="error">{message}</StateMessage>}
      {conflict && <Button onClick={onShowLatest}>Xem bản mới</Button>}
      <form onSubmit={onSave} className="note-editor">
        <label className="note-editor__title">
          Tiêu đề
          <input value={draft.title} onChange={(e) => change({ title: e.target.value })} />
        </label>
        <label>
          Nội dung
          <textarea
            rows={20}
            value={draft.body}
            onChange={(e) => change({ body: e.target.value })}
          />
        </label>
        <section aria-labelledby="note-preview" className="note-preview">
          <h3 id="note-preview">Xem trước</h3>
          <NoteBody text={draft.body} />
        </section>
        <div className="form-actions">
          <Button type="submit" variant="primary">
            Lưu
          </Button>
          {noteId !== null && (
            <>
              <Link to={`/learning/notes/${noteId}` as "/"} className="button button--outline">
                Về trang đọc
              </Link>
              <Button onClick={onDelete}>Xoá</Button>
            </>
          )}
          {justSaved && <span role="status">Đã lưu</span>}
        </div>
      </form>
    </LearningPage>
  );
}

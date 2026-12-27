import { useInfiniteQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { whenText } from "../../hub/time";
import { Button } from "../../hub/ui/Button";
import { StateMessage } from "../../hub/ui/StateMessage";
import { listNotes } from "./api";
import { errorText, notesKey } from "./board";
import { LearningPage } from "./LearningPage";
import { NoteView } from "./NoteView";

function NoteList() {
  const query = useInfiniteQuery({
    queryKey: notesKey,
    queryFn: ({ pageParam }) => listNotes(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const notes = query.data?.pages.flatMap((page) => page.items) ?? [];
  const now = new Date();

  return (
    <nav aria-label="Danh sách ghi chú" className="note-list">
      {query.isPending && <StateMessage kind="loading">Đang tải…</StateMessage>}
      {query.isError && (
        <StateMessage kind="error">
          {errorText(query.error, "Không tải được danh sách ghi chú.")}
        </StateMessage>
      )}
      {query.data && notes.length === 0 && (
        <StateMessage kind="empty">Chưa có ghi chú nào.</StateMessage>
      )}
      <ul>
        {notes.map((note) => (
          <li key={note.id}>
            <Link to={`/learning/notes/${note.id}` as "/"}>
              <span className="note-list__title">{note.title}</span>
              <time dateTime={note.updated_at}>{whenText(note.updated_at, now)}</time>
            </Link>
          </li>
        ))}
      </ul>
      {query.hasNextPage && (
        <Button disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
          Tải thêm
        </Button>
      )}
    </nav>
  );
}

/** The list, and beside it the note that the address names. On a phone, one or the other. */
export function NotesPage() {
  const { noteId } = useParams({ strict: false }) as { noteId?: string };
  return (
    <LearningPage
      actions={
        <Link to={"/learning/notes/new" as "/"} className="button button--primary">
          Viết ghi chú
        </Link>
      }
    >
      <div className="notes" data-reading={noteId !== undefined}>
        <NoteList />
        <div className="notes__reader">
          {noteId === undefined ? (
            <p className="state notes__hint">Chọn một ghi chú để đọc.</p>
          ) : (
            <>
              <Link to={"/learning/notes" as "/"} className="notes__back">
                Tất cả ghi chú
              </Link>
              <NoteView key={noteId} noteId={noteId} />
            </>
          )}
        </div>
      </div>
    </LearningPage>
  );
}

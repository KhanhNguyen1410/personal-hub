import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { listNotes } from "./api";
import { errorText, notesKey } from "./board";
import { LearningPage } from "./LearningPage";

export function NotesPage() {
  const query = useInfiniteQuery({
    queryKey: notesKey,
    queryFn: ({ pageParam }) => listNotes(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const notes = query.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <LearningPage>
      <Link to={"/learning/notes/new" as "/"}>Ghi chú mới</Link>
      {query.isError && <p role="alert">{errorText(query.error, "Không tải được ghi chú.")}</p>}
      <ul className="note-list">
        {notes.map((note) => (
          <li key={note.id}>
            <Link to={`/learning/notes/${note.id}` as "/"}>{note.title}</Link>{" "}
            <time dateTime={note.updated_at}>
              {new Date(note.updated_at).toLocaleDateString("vi-VN")}
            </time>
          </li>
        ))}
      </ul>
      {query.hasNextPage && (
        <button
          type="button"
          disabled={query.isFetchingNextPage}
          onClick={() => query.fetchNextPage()}
        >
          Tải thêm
        </button>
      )}
    </LearningPage>
  );
}

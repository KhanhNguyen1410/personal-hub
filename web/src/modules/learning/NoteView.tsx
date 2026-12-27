import { Link } from "@tanstack/react-router";
import { whenText } from "../../hub/time";
import { StateMessage } from "../../hub/ui/StateMessage";
import { NoteBody } from "./NoteBody";
import { noteErrorText, useNote } from "./useNote";

const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

/** One note, for reading. */
export function NoteView({ noteId }: { noteId: string }) {
  const note = useNote(noteId);
  if (note.isError) return <StateMessage kind="error">{noteErrorText(note.error)}</StateMessage>;
  if (!note.data) return <StateMessage kind="loading">Đang tải…</StateMessage>;
  const { title, body, updated_at } = note.data;
  return (
    <article aria-labelledby="note-title" className="note">
      <div className="note__head">
        <h2 id="note-title">{title}</h2>
        <Link to={`/learning/notes/${noteId}/edit` as "/"} className="button button--outline">
          Sửa
        </Link>
      </div>
      <p className="note__when">Sửa {lowerFirst(whenText(updated_at, new Date()))}</p>
      <NoteBody text={body} />
    </article>
  );
}

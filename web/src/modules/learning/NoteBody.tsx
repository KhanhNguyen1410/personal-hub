import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

// WATCH: không thêm `rehype-raw`: nó biến HTML thô trong note thành DOM thật (`<img onerror>`).
// Không có nó, react-markdown coi HTML là chữ, và chặn `javascript:` ở href.
export function NoteBody({ text }: { text: string }) {
  return (
    <div className="note-body">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _node, ...props }) => <a {...props} target="_blank" rel="noreferrer" />,
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}

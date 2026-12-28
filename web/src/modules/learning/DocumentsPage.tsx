import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, useState } from "react";
import { whenText } from "../../hub/time";
import { Button } from "../../hub/ui/Button";
import { StateMessage } from "../../hub/ui/StateMessage";
import {
  type Document,
  deleteDocument,
  downloadDocument,
  listDocuments,
  MAX_UPLOAD_BYTES,
  renameDocument,
  uploadDocument,
} from "./api";
import { documentsKey, errorText } from "./board";
import { LearningPage } from "./LearningPage";

const TOO_BIG = "Tệp lớn hơn 20 MB.";
const EMPTY_FILE = "Tệp rỗng.";
const UPLOAD_FAILED = "Không tải lên được.";
const DOWNLOAD_FAILED = "Không tải về được.";
const RENAME_FAILED = "Không đổi tên được.";
const DELETE_FAILED = "Không xoá được.";
const KIB = 1024;
const MIB = KIB * KIB;

export function formatSize(bytes: number): string {
  if (bytes >= MIB) return `${(bytes / MIB).toFixed(1)} MB`;
  if (bytes >= KIB) return `${(bytes / KIB).toFixed(1)} KB`;
  return `${bytes} B`;
}

export function DocumentsPage() {
  const client = useQueryClient();
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const query = useInfiniteQuery({
    queryKey: documentsKey,
    queryFn: ({ pageParam }) => listDocuments(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const documents = query.data?.pages.flatMap((page) => page.items) ?? [];

  const now = new Date();

  /** Run one action; any failure becomes the message, so no handler leaves a rejected promise. */
  async function attempt(action: () => Promise<unknown>, failure: string) {
    setMessage(null);
    try {
      await action();
    } catch (error) {
      setMessage(errorText(error, failure));
    }
  }

  const refresh = () => client.invalidateQueries({ queryKey: documentsKey });

  async function onPick(event: ChangeEvent<HTMLInputElement>) {
    const input = event.target;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    if (file.size === 0) return setMessage(EMPTY_FILE);
    if (file.size > MAX_UPLOAD_BYTES) return setMessage(TOO_BIG);
    setUploading(true);
    await attempt(async () => {
      await uploadDocument(file);
      await refresh();
    }, UPLOAD_FAILED);
    setUploading(false);
  }

  async function onRename(doc: Document) {
    const name = window.prompt("Tên mới", doc.name)?.trim();
    if (!name || name === doc.name) return;
    await attempt(async () => {
      await renameDocument(doc.id, name);
      await refresh();
    }, RENAME_FAILED);
  }

  async function onDelete(doc: Document) {
    if (!window.confirm(`Xoá ${doc.name}?`)) return;
    await attempt(async () => {
      await deleteDocument(doc.id);
      await refresh();
    }, DELETE_FAILED);
  }

  return (
    <LearningPage
      actions={
        <label className="button button--primary file-button">
          Chọn tệp
          <input type="file" className="visually-hidden" disabled={uploading} onChange={onPick} />
        </label>
      }
    >
      {uploading && <StateMessage kind="loading">Đang tải lên…</StateMessage>}
      {message && <StateMessage kind="error">{message}</StateMessage>}
      {query.isPending && <StateMessage kind="loading">Đang tải…</StateMessage>}
      {query.isError && (
        <StateMessage kind="error">
          {errorText(query.error, "Không tải được danh sách.")}
        </StateMessage>
      )}
      {query.data && documents.length === 0 && (
        <StateMessage kind="empty">Chưa có tài liệu nào. Mỗi tệp tối đa 20 MB.</StateMessage>
      )}
      {documents.length > 0 && (
        <div className="table-scroll">
          <table className="data-table documents">
            <thead>
              <tr>
                <th scope="col">Tên</th>
                <th scope="col">Cỡ</th>
                <th scope="col">Tải lên</th>
                <th scope="col">
                  <span className="visually-hidden">Thao tác</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td className="documents__name">{doc.name}</td>
                  <td>{formatSize(doc.size_bytes)}</td>
                  <td>{whenText(doc.created_at, now)}</td>
                  <td className="documents__actions">
                    <Button
                      variant="text"
                      aria-label={`Tải về ${doc.name}`}
                      onClick={() => attempt(() => downloadDocument(doc), DOWNLOAD_FAILED)}
                    >
                      Tải về
                    </Button>
                    <Button
                      variant="text"
                      aria-label={`Đổi tên ${doc.name}`}
                      onClick={() => onRename(doc)}
                    >
                      Đổi tên
                    </Button>
                    <Button
                      variant="text"
                      aria-label={`Xoá ${doc.name}`}
                      onClick={() => onDelete(doc)}
                    >
                      Xoá
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {query.hasNextPage && (
        <Button disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
          Tải thêm
        </Button>
      )}
    </LearningPage>
  );
}

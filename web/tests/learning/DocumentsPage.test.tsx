import { File as NodeFile } from "node:buffer";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { MAX_UPLOAD_BYTES } from "../../src/modules/learning/api";
import { CORE, LEARNING, renderAt, serve } from "../helpers";
import { server } from "../setup";
import { DOCUMENTS_URL, doc, problem } from "./support";

const PAGE = "/hub/learning/documents";
const ID = "00000000-0000-4000-8000-0000000000d1";

afterEach(() => {
  vi.restoreAllMocks();
});

function serveDocuments(items = [doc({ id: ID })]) {
  serve([CORE, LEARNING]);
  const state = { items };
  server.use(
    http.get(DOCUMENTS_URL, () => HttpResponse.json({ items: state.items, next_cursor: null })),
  );
  return state;
}

// WATCH: Vitest không đọc được byte của `File` của jsdom khi nó làm body của fetch; `File` của Node thì được.
// Trình duyệt thật không có giới hạn này (kiểm bằng Chromium ở Bước 3 của Task 7).
const readableFile = (parts: BlobPart[] | Uint8Array[], name: string) =>
  new NodeFile(parts as never, name) as unknown as File;

const picker = () => screen.findByLabelText("Chọn tệp") as Promise<HTMLInputElement>;

test("lists documents with a readable size", async () => {
  serveDocuments([doc({ id: ID, name: "bao-cao.pdf", size_bytes: 1536 })]);
  renderAt(PAGE);

  const row = (await screen.findByRole("row", { name: /bao-cao\.pdf/ })) as HTMLElement;
  expect(within(row).getByText("1.5 KB")).toBeVisible();
});

test("upload sends the raw file with its encoded name", async () => {
  const state = serveDocuments();
  const seen: { url: string; type: string | null; bytes: number[] }[] = [];
  server.use(
    http.post(DOCUMENTS_URL, async ({ request }) => {
      seen.push({
        url: request.url,
        type: request.headers.get("Content-Type"),
        bytes: [...new Uint8Array(await request.arrayBuffer())],
      });
      state.items = [doc({ id: "new", name: "Báo cáo #1.pdf" }), ...state.items];
      return HttpResponse.json(state.items[0], { status: 201 });
    }),
  );
  renderAt(PAGE);
  const file = readableFile([new Uint8Array([1, 2, 3, 255])], "Báo cáo #1.pdf");

  await userEvent.setup().upload(await picker(), file);

  expect(await screen.findByRole("row", { name: /Báo cáo #1\.pdf/ })).toBeVisible();
  expect(seen).toHaveLength(1);
  expect(seen[0]?.url).toContain("name=B%C3%A1o%20c%C3%A1o%20%231.pdf");
  expect(seen[0]?.type).toBe("application/octet-stream");
  expect(seen[0]?.bytes).toEqual([1, 2, 3, 255]);
});

test("file over 20 MiB is refused before any request", async () => {
  serveDocuments();
  let posts = 0;
  server.use(
    http.post(DOCUMENTS_URL, () => {
      posts += 1;
      return HttpResponse.json(doc(), { status: 201 });
    }),
  );
  renderAt(PAGE);
  const big = new File(["x"], "lon.bin");
  Object.defineProperty(big, "size", { value: MAX_UPLOAD_BYTES + 1 });

  await userEvent.setup().upload(await picker(), big);

  expect(await screen.findByRole("alert")).toHaveTextContent("Tệp lớn hơn 20 MB.");
  expect(posts).toBe(0);
});

test("an empty file is refused before any request", async () => {
  serveDocuments();
  let posts = 0;
  server.use(
    http.post(DOCUMENTS_URL, () => {
      posts += 1;
      return HttpResponse.json(doc(), { status: 201 });
    }),
  );
  renderAt(PAGE);

  await userEvent.setup().upload(await picker(), new File([], "rong.txt"));

  expect(await screen.findByRole("alert")).toHaveTextContent("Tệp rỗng.");
  expect(posts).toBe(0);
});

test("the picker is locked while uploading", async () => {
  serveDocuments();
  server.use(
    http.post(DOCUMENTS_URL, async () => {
      await delay(100);
      return HttpResponse.json(doc({ id: "n" }), { status: 201 });
    }),
  );
  renderAt(PAGE);
  const input = await picker();

  await userEvent.setup().upload(input, readableFile(["a"], "a.txt"));

  expect(await screen.findByText("Đang tải lên…")).toBeVisible();
  expect(input).toBeDisabled();
  await waitFor(() => expect(input).toBeEnabled());
  expect(screen.queryByText("Đang tải lên…")).toBeNull();
});

test("server error during upload is shown and the button works again", async () => {
  serveDocuments();
  server.use(http.post(DOCUMENTS_URL, () => problem("document-too-large", 413)));
  renderAt(PAGE);
  const input = await picker();

  await userEvent.setup().upload(input, readableFile(["a"], "a.txt"));

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tải lên được.");
  expect(input).toBeEnabled();
});

test("download asks the api with the token and uses the document name", async () => {
  serveDocuments([doc({ id: ID, name: "Báo cáo.pdf" })]);
  const auth: (string | null)[] = [];
  server.use(
    http.get(`${DOCUMENTS_URL}/${ID}/content`, ({ request }) => {
      auth.push(request.headers.get("Authorization"));
      return new HttpResponse(new Uint8Array([9, 8, 7]), {
        headers: { "Content-Disposition": 'attachment; filename="document"' },
      });
    }),
  );
  const blobs: Blob[] = [];
  URL.createObjectURL = vi.fn((blob: Blob) => {
    blobs.push(blob);
    return "blob:fake";
  });
  URL.revokeObjectURL = vi.fn();
  const names: string[] = [];
  const attached: boolean[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    names.push(this.download);
    attached.push(this.isConnected);
  });
  renderAt(PAGE);

  await userEvent.setup().click(await screen.findByRole("button", { name: "Tải về Báo cáo.pdf" }));

  await waitFor(() => expect(names).toEqual(["Báo cáo.pdf"]));
  // WATCH: revoking in the same tick can cancel the download in Firefox/Safari.
  expect(attached).toEqual([true]);
  expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:fake"), {
    timeout: 3000,
  });
  expect(auth).toEqual(["Bearer t"]);
  const saved = blobs[0] as Blob;
  expect([...new Uint8Array(await saved.arrayBuffer())]).toEqual([9, 8, 7]);
});

test("rename sends the new name", async () => {
  const state = serveDocuments([doc({ id: ID, name: "cu.pdf" })]);
  const puts: unknown[] = [];
  server.use(
    http.put(`${DOCUMENTS_URL}/${ID}`, async ({ request }) => {
      const body = (await request.json()) as { name: string };
      puts.push(body);
      state.items = [doc({ id: ID, name: body.name })];
      return HttpResponse.json(state.items[0]);
    }),
  );
  vi.spyOn(window, "prompt").mockReturnValue("moi.pdf");
  renderAt(PAGE);

  await userEvent.setup().click(await screen.findByRole("button", { name: "Đổi tên cu.pdf" }));

  expect(await screen.findByRole("row", { name: /moi\.pdf/ })).toBeVisible();
  expect(puts).toEqual([{ name: "moi.pdf" }]);
});

test("delete asks first", async () => {
  const state = serveDocuments();
  let deletes = 0;
  server.use(
    http.delete(`${DOCUMENTS_URL}/${ID}`, () => {
      deletes += 1;
      state.items = [];
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  renderAt(PAGE);
  const user = userEvent.setup();
  const button = await screen.findByRole("button", { name: "Xoá bao-cao.pdf" });

  await user.click(button);
  expect(deletes).toBe(0);

  confirm.mockReturnValue(true);
  await user.click(button);

  await waitFor(() => expect(screen.queryByRole("row", { name: /bao-cao/ })).toBeNull());
  expect(deletes).toBe(1);
});

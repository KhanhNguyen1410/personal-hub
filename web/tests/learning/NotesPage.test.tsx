import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { CORE, LEARNING, renderAt, serve } from "../helpers";
import { server } from "../setup";
import { NOTES_URL, note, problem } from "./support";

test("notes list shows titles and loads more", async () => {
  serve([CORE, LEARNING]);
  const cursors: (string | null)[] = [];
  server.use(
    http.get(NOTES_URL, ({ request }) => {
      const cursor = new URL(request.url).searchParams.get("cursor");
      cursors.push(cursor);
      return cursor
        ? HttpResponse.json({ items: [note({ id: "2", title: "Trang hai" })], next_cursor: null })
        : HttpResponse.json({
            items: [note({ id: "1", title: "Trang một" })],
            next_cursor: "c2",
          });
    }),
  );
  renderAt("/hub/learning/notes");

  expect(await screen.findByRole("link", { name: /Trang một/ })).toHaveAttribute(
    "href",
    "/hub/learning/notes/1",
  );
  await userEvent.setup().click(screen.getByRole("button", { name: "Tải thêm" }));

  expect(await screen.findByRole("link", { name: /Trang hai/ })).toBeVisible();
  expect(cursors).toEqual([null, "c2"]);
  expect(screen.queryByRole("button", { name: "Tải thêm" })).toBeNull();
  expect(screen.getByRole("link", { name: "Viết ghi chú" })).toHaveAttribute(
    "href",
    "/hub/learning/notes/new",
  );
});

const TEMPORAL = "00000000-0000-4000-8000-0000000000c1";
const ANSIBLE = "00000000-0000-4000-8000-0000000000c2";
const GONE = "00000000-0000-4000-8000-0000000000c9";

function serveNotes() {
  serve([CORE, LEARNING]);
  const notes = [
    note({ id: TEMPORAL, title: "Temporal", body: "**đậm**\n\n<img src=x onerror=alert(1)>" }),
    note({ id: ANSIBLE, title: "Ansible", body: "playbook" }),
  ];
  server.use(
    http.get(NOTES_URL, () => HttpResponse.json({ items: notes, next_cursor: null })),
    http.get(`${NOTES_URL}/:id`, ({ params }) => {
      const found = notes.find((item) => item.id === params.id);
      return found ? HttpResponse.json(found) : problem("not-found", 404);
    }),
  );
}

test("the address of a note opens it beside the list, and the list marks it", async () => {
  serveNotes();
  renderAt(`/hub/learning/notes/${TEMPORAL}`);

  const article = await screen.findByRole("article", { name: "Temporal" });

  expect(within(article).getByText("đậm").tagName).toBe("STRONG");
  expect(article.querySelector("img")).toBeNull();
  expect(within(article).getByRole("link", { name: "Sửa" })).toHaveAttribute(
    "href",
    `/hub/learning/notes/${TEMPORAL}/edit`,
  );
  const list = within(screen.getByRole("navigation", { name: "Danh sách ghi chú" }));
  expect(await list.findByRole("link", { name: /Temporal/ })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(list.getByRole("link", { name: /Ansible/ })).not.toHaveAttribute("aria-current");
});

test("choosing another note shows that one", async () => {
  serveNotes();
  renderAt(`/hub/learning/notes/${TEMPORAL}`);
  await screen.findByRole("article", { name: "Temporal" });

  await userEvent.setup().click(await screen.findByRole("link", { name: /Ansible/ }));

  expect(await screen.findByRole("article", { name: "Ansible" })).toHaveTextContent("playbook");
});

test("a deleted note says so, and the list stays", async () => {
  serveNotes();
  renderAt(`/hub/learning/notes/${GONE}`);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ghi chú.");
  expect(await screen.findByRole("link", { name: /Temporal/ })).toBeVisible();
});

test("no notes yet is said in words", async () => {
  serve([CORE, LEARNING]);
  server.use(http.get(NOTES_URL, () => HttpResponse.json({ items: [], next_cursor: null })));
  renderAt("/hub/learning/notes");

  expect(await screen.findByText("Chưa có ghi chú nào.")).toBeVisible();
});

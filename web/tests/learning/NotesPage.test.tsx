import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { CORE, LEARNING, renderAt, serve } from "../helpers";
import { server } from "../setup";
import { NOTES_URL, note } from "./support";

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

  expect(await screen.findByRole("link", { name: "Trang một" })).toHaveAttribute(
    "href",
    "/hub/learning/notes/1",
  );
  await userEvent.setup().click(screen.getByRole("button", { name: "Tải thêm" }));

  expect(await screen.findByRole("link", { name: "Trang hai" })).toBeVisible();
  expect(cursors).toEqual([null, "c2"]);
  expect(screen.queryByRole("button", { name: "Tải thêm" })).toBeNull();
  expect(screen.getByRole("link", { name: "Ghi chú mới" })).toHaveAttribute(
    "href",
    "/hub/learning/notes/new",
  );
});

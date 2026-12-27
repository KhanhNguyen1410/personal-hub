import type { DragDropContext, DropResult, ResponderProvided } from "@hello-pangea/dnd";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, HttpResponse, http } from "msw";
import { expect, test, vi } from "vitest";
import { renderAt } from "../helpers";
import { server } from "../setup";
import { type Columns, problem, serveBoard, TASKS_URL, task } from "./support";

// WATCH: jsdom không kéo thả được; bắt `onDragEnd` mà trang đưa cho DragDropContext rồi gọi trực tiếp.
type EndHandler = React.ComponentProps<typeof DragDropContext>["onDragEnd"];
const dnd = vi.hoisted(() => ({ onDragEnd: null as EndHandler | null }));

/** Drop a card the way the library would, and wait until the page has dealt with it. */
async function dragEnd(result: DropResult) {
  await act(async () => {
    await (dnd.onDragEnd?.(result, {} as ResponderProvided) as unknown as Promise<void>);
  });
}
vi.mock("@hello-pangea/dnd", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@hello-pangea/dnd")>();
  return {
    ...actual,
    DragDropContext: (props: React.ComponentProps<typeof actual.DragDropContext>) => {
      dnd.onDragEnd = props.onDragEnd;
      return <actual.DragDropContext {...props} />;
    },
  };
});

const column = (name: string) => screen.findByRole("region", { name });
const BOARD = "/hub/learning/tasks";
const ID_A = "00000000-0000-4000-8000-00000000000a";
const ID_B = "00000000-0000-4000-8000-00000000000b";

function drop(id: string, from: string, to: string, index: number): DropResult {
  return {
    draggableId: id,
    type: "DEFAULT",
    reason: "DROP",
    mode: "FLUID",
    combine: null,
    source: { droppableId: from, index: 0 },
    destination: { droppableId: to, index },
  };
}

test("shows each task in its column", async () => {
  serveBoard({
    todo: { items: [task({ id: ID_A, title: "Học SQL" })], next_cursor: null },
    doing: { items: [task({ id: ID_B, title: "Đọc sách", status: "doing" })], next_cursor: null },
  });
  renderAt(BOARD);

  expect(
    await within(await column("Cần làm")).findByRole("link", { name: "Học SQL" }),
  ).toBeVisible();
  expect(within(await column("Đang làm")).getByRole("link", { name: "Đọc sách" })).toBeVisible();
  expect(within(await column("Xong")).queryAllByRole("link")).toHaveLength(0);
});

test("a card has an accessible drag handle and links to its edit page", async () => {
  serveBoard({ todo: { items: [task({ id: ID_A, title: "Học SQL" })], next_cursor: null } });
  renderAt(BOARD);

  const todo = await column("Cần làm");

  expect(await within(todo).findByRole("button", { name: "Di chuyển Học SQL" })).toBeVisible();
  expect(within(todo).getByRole("link", { name: "Học SQL" })).toHaveAttribute(
    "href",
    `/hub/learning/tasks/${ID_A}`,
  );
});

test("adding a task clears the box and shows the card on top", async () => {
  const old = task({ id: ID_A, title: "Cũ" });
  const columns: Columns = { todo: { items: [old], next_cursor: null } };
  serveBoard(columns);
  let sent: unknown = null;
  server.use(
    http.post(TASKS_URL, async ({ request }) => {
      sent = await request.json();
      const created = task({ id: ID_B, title: "Học Redis" });
      columns.todo = { items: [created, old], next_cursor: null };
      return HttpResponse.json(created, { status: 201 });
    }),
  );
  renderAt(BOARD);
  const todo = await column("Cần làm");
  await within(todo).findByRole("link", { name: "Cũ" });

  const box = within(todo).getByRole("textbox", { name: "Việc mới" });
  await userEvent.setup().type(box, "Học Redis{Enter}");

  await waitFor(() => expect(box).toHaveValue(""));
  const titles = within(todo)
    .getAllByRole("link")
    .map((link) => link.textContent);
  expect(titles).toEqual(["Học Redis", "Cũ"]);
  expect(sent).toMatchObject({ title: "Học Redis", status: "todo" });
});

test("pressing Enter twice while the first add is in flight creates one task", async () => {
  serveBoard({});
  let posts = 0;
  server.use(
    http.post(TASKS_URL, async () => {
      posts += 1;
      await delay(100);
      return HttpResponse.json(task({ id: ID_B, title: "Một lần" }), { status: 201 });
    }),
  );
  renderAt(BOARD);

  const box = within(await column("Cần làm")).getByRole("textbox", { name: "Việc mới" });
  await userEvent.setup().type(box, "Một lần{Enter}{Enter}");

  await waitFor(() => expect(box).toHaveValue(""));
  expect(posts).toBe(1);
});

test("a blank title is not sent", async () => {
  serveBoard({});
  let posted = false;
  server.use(
    http.post(TASKS_URL, () => {
      posted = true;
      return HttpResponse.json(task(), { status: 201 });
    }),
  );
  renderAt(BOARD);

  const box = within(await column("Cần làm")).getByRole("textbox", { name: "Việc mới" });
  await userEvent.setup().type(box, "   {Enter}");

  expect(posted).toBe(false);
});

test("load more appends the next page", async () => {
  const calls = serveBoard({});
  server.use(
    http.get(TASKS_URL, ({ request }) => {
      const url = new URL(request.url);
      if (url.searchParams.get("status") !== "todo") {
        return HttpResponse.json({ items: [], next_cursor: null });
      }
      calls.push(url.searchParams.get("cursor") ?? "first");
      return url.searchParams.get("cursor") === "c2"
        ? HttpResponse.json({ items: [task({ id: ID_B, title: "Hai" })], next_cursor: null })
        : HttpResponse.json({ items: [task({ id: ID_A, title: "Một" })], next_cursor: "c2" });
    }),
  );
  renderAt(BOARD);
  const todo = await column("Cần làm");

  await userEvent.setup().click(await within(todo).findByRole("button", { name: "Tải thêm" }));

  await within(todo).findByRole("link", { name: "Hai" });
  expect(
    within(todo)
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual(["Một", "Hai"]);
  expect(within(todo).queryByRole("button", { name: "Tải thêm" })).toBeNull();
});

test("overdue task is labelled in text, done task is not", async () => {
  serveBoard({
    todo: { items: [task({ id: ID_A, title: "Trễ", due_date: "2000-01-01" })], next_cursor: null },
    doing: {
      items: [task({ id: ID_B, title: "Đúng hạn", status: "doing", due_date: "2999-01-01" })],
      next_cursor: null,
    },
    done: {
      items: [
        task({
          id: "00000000-0000-4000-8000-00000000000c",
          title: "Xong rồi",
          status: "done",
          due_date: "2000-01-01",
        }),
      ],
      next_cursor: null,
    },
  });
  renderAt(BOARD);

  expect(await within(await column("Cần làm")).findByText(/^Quá hạn/)).toBeVisible();
  expect(within(await column("Đang làm")).queryByText(/^Quá hạn/)).toBeNull();
  await within(await column("Xong")).findByRole("link", { name: "Xong rồi" });
  expect(within(await column("Xong")).queryByText(/^Quá hạn/)).toBeNull();
});

test("a successful move shows the card in the new column and sends its anchor", async () => {
  const reading = task({ id: ID_B, title: "Đọc sách", status: "doing" });
  const columns: Columns = {
    todo: { items: [task({ id: ID_A, title: "Học SQL" })], next_cursor: null },
    doing: { items: [reading], next_cursor: null },
  };
  serveBoard(columns);
  let sent: unknown = null;
  server.use(
    http.post(`${TASKS_URL}/${ID_A}/move`, async ({ request }) => {
      sent = await request.json();
      const moved = task({ id: ID_A, title: "Học SQL", status: "doing" });
      columns.todo = { items: [], next_cursor: null };
      columns.doing = { items: [reading, moved], next_cursor: null };
      return HttpResponse.json(moved);
    }),
  );
  renderAt(BOARD);
  await within(await column("Cần làm")).findByRole("link", { name: "Học SQL" });
  await within(await column("Đang làm")).findByRole("link", { name: "Đọc sách" });

  await dragEnd(drop(ID_A, "todo", "doing", 1));

  const doing = await column("Đang làm");
  expect(
    within(doing)
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual(["Đọc sách", "Học SQL"]);
  expect(within(await column("Cần làm")).queryAllByRole("link")).toHaveLength(0);
  expect(sent).toEqual({ status: "doing", after_id: ID_B });
});

test("failed move reloads the board and says so", async () => {
  const calls = serveBoard({
    todo: { items: [task({ id: ID_A, title: "Học SQL" })], next_cursor: null },
  });
  server.use(http.post(`${TASKS_URL}/${ID_A}/move`, () => problem("stale-position", 409)));
  renderAt(BOARD);
  await within(await column("Cần làm")).findByRole("link", { name: "Học SQL" });
  const before = calls.length;

  await dragEnd(drop(ID_A, "todo", "doing", 0));

  expect(await screen.findByRole("alert")).toHaveTextContent("Không chuyển được, đã tải lại bảng.");
  await waitFor(() =>
    expect(calls.slice(before)).toEqual(expect.arrayContaining(["todo:", "doing:"])),
  );
  expect(within(await column("Cần làm")).getByRole("link", { name: "Học SQL" })).toBeVisible();
});

test("dropping a card where it was does nothing", async () => {
  serveBoard({ todo: { items: [task({ id: ID_A })], next_cursor: null } });
  let moved = false;
  server.use(
    http.post(`${TASKS_URL}/${ID_A}/move`, () => {
      moved = true;
      return HttpResponse.json(task());
    }),
  );
  renderAt(BOARD);
  await within(await column("Cần làm")).findByRole("link", { name: "Học SQL" });

  await dragEnd(drop(ID_A, "todo", "todo", 0));
  await dragEnd({ ...drop(ID_A, "todo", "todo", 0), destination: null });

  expect(moved).toBe(false);
});

test("missing scope on adding says to log in again", async () => {
  serveBoard({});
  server.use(http.post(TASKS_URL, () => problem("insufficient-scope", 403)));
  renderAt(BOARD);

  const box = within(await column("Cần làm")).getByRole("textbox", { name: "Việc mới" });
  await userEvent.setup().type(box, "Việc{Enter}");

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Tài khoản chưa có quyền, hãy đăng nhập lại.",
  );
});

/** A board whose moves are counted; the server is slow enough for a second press to come first. */
function serveMoves(titles: { [id: string]: string }) {
  const items = Object.entries(titles).map(([id, title]) => task({ id, title }));
  const columns: Columns = { todo: { items, next_cursor: null } };
  serveBoard(columns);
  const moves: unknown[] = [];
  server.use(
    http.post(`${TASKS_URL}/:id/move`, async ({ request, params }) => {
      moves.push({ id: params.id, ...((await request.json()) as object) });
      await delay(50);
      const id = String(params.id);
      const moved = task({ id, title: titles[id], status: "doing" });
      columns.todo = { items: items.filter((item) => item.id !== id), next_cursor: null };
      columns.doing = { items: [moved], next_cursor: null };
      return HttpResponse.json(moved);
    }),
  );
  return moves;
}

test("the button on a card moves it to the top of the next column, and focus follows", async () => {
  const moves = serveMoves({ [ID_A]: "Học SQL" });
  renderAt(BOARD);

  await userEvent.setup().click(await screen.findByRole("button", { name: "Bắt đầu: Học SQL" }));

  const doing = within(await column("Đang làm"));
  expect(await doing.findByRole("link", { name: "Học SQL" })).toHaveFocus();
  expect(doing.getByRole("button", { name: "Xong: Học SQL" })).toBeVisible();
  await waitFor(() => expect(moves).toEqual([{ id: ID_A, status: "doing", after_id: null }]));
});

test("a double click moves one card, not the one that slides into its place", async () => {
  const moves = serveMoves({ [ID_A]: "Học SQL", [ID_B]: "Đọc sách" });
  renderAt(BOARD);
  const first = await screen.findByRole("button", { name: "Bắt đầu: Học SQL" });
  const second = screen.getByRole("button", { name: "Bắt đầu: Đọc sách" });
  const user = userEvent.setup();

  await user.click(first);
  await user.click(second);

  await waitFor(() => expect(moves).toHaveLength(1));
  expect(within(await column("Cần làm")).getByRole("link", { name: "Đọc sách" })).toBeVisible();
});

test("a card whose move is refused goes back, and the page says so", async () => {
  serveMoves({ [ID_A]: "Học SQL" });
  server.use(http.post(`${TASKS_URL}/${ID_A}/move`, () => problem("boom", 500)));
  renderAt(BOARD);

  await userEvent.setup().click(await screen.findByRole("button", { name: "Bắt đầu: Học SQL" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Không chuyển được");
  expect(
    await within(await column("Cần làm")).findByRole("link", { name: "Học SQL" }),
  ).toBeVisible();
});

test("a column says how many tasks it has, and '+' when there are more to load", async () => {
  serveBoard({
    todo: { items: [task({ id: ID_A })], next_cursor: "c2" },
    doing: { items: [task({ id: ID_B, status: "doing" })], next_cursor: null },
  });
  renderAt(BOARD);

  expect(await within(await column("Cần làm")).findByText("1+")).toBeVisible();
  expect(await within(await column("Đang làm")).findByText("1")).toBeVisible();
  expect(await within(await column("Xong")).findByText("Không có việc nào ở đây.")).toBeVisible();
});

test("the button in the header takes me to the box for a new task", async () => {
  serveBoard({});
  renderAt(BOARD);

  await userEvent.setup().click(await screen.findByRole("button", { name: "Thêm việc" }));

  expect(screen.getByRole("textbox", { name: "Việc mới" })).toHaveFocus();
});

test("a reload that started before the move does not put the card back", async () => {
  serveMoves({ [ID_A]: "Học SQL" });
  renderAt(BOARD);
  const button = await screen.findByRole("button", { name: "Bắt đầu: Học SQL" });
  await within(await column("Đang làm")).findByText("0");
  const before = [task({ id: ID_A, title: "Học SQL" })];
  let asked = 0;
  // Back on the tab: the board asks again, and the answer, read before the move, comes after it.
  server.use(
    http.get(
      TASKS_URL,
      async ({ request }) => {
        const todo = new URL(request.url).searchParams.get("status") === "todo";
        asked += 1;
        await delay(150);
        return HttpResponse.json({ items: todo ? before : [], next_cursor: null });
      },
      { once: true },
    ),
  );
  act(() => {
    window.dispatchEvent(new Event("visibilitychange"));
  });
  await waitFor(() => expect(asked).toBe(1));

  await userEvent.setup().click(button);
  await act(() => delay(400));

  expect(within(await column("Đang làm")).getByRole("link", { name: "Học SQL" })).toBeVisible();
  expect(within(await column("Cần làm")).queryByRole("link", { name: "Học SQL" })).toBeNull();
});

test("a move into a column that did not load does not pretend to know what is in it", async () => {
  serveMoves({ [ID_A]: "Học SQL" });
  server.use(
    http.get(TASKS_URL, ({ request }) =>
      new URL(request.url).searchParams.get("status") === "doing"
        ? problem("upstream", 502)
        : undefined,
    ),
  );
  renderAt(BOARD);
  const doing = await column("Đang làm");
  await within(doing).findByRole("alert");

  await userEvent.setup().click(await screen.findByRole("button", { name: "Bắt đầu: Học SQL" }));
  await act(() => delay(300));

  expect(await within(doing).findByRole("alert")).toHaveTextContent("Không tải được cột này.");
  expect(within(doing).queryByText("1")).toBeNull();
});

test("a move keeps the pages that were loaded", async () => {
  const columns: Columns = { todo: { items: [task({ id: ID_A })], next_cursor: "c2" } };
  serveBoard(columns);
  server.use(
    http.get(TASKS_URL, ({ request }) =>
      new URL(request.url).searchParams.get("cursor") === "c2"
        ? HttpResponse.json({ items: [task({ id: ID_B, title: "Trang hai" })], next_cursor: null })
        : undefined,
    ),
    http.post(`${TASKS_URL}/${ID_A}/move`, () => {
      columns.todo = { items: [], next_cursor: "c2" };
      columns.doing = { items: [task({ id: ID_A, status: "doing" })], next_cursor: null };
      return HttpResponse.json(task({ id: ID_A, status: "doing" }));
    }),
  );
  renderAt(BOARD);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Tải thêm" }));
  const todo = await column("Cần làm");
  await within(todo).findByRole("link", { name: "Trang hai" });

  await user.click(screen.getByRole("button", { name: "Bắt đầu: Học SQL" }));
  await act(() => delay(300));

  expect(within(todo).getByRole("link", { name: "Trang hai" })).toBeVisible();
});

test("while a move is on its way the other cards say that they cannot be moved", async () => {
  serveMoves({ [ID_A]: "Học SQL", [ID_B]: "Đọc sách" });
  renderAt(BOARD);

  await userEvent.setup().click(await screen.findByRole("button", { name: "Bắt đầu: Học SQL" }));

  const other = screen.getByRole("button", { name: "Bắt đầu: Đọc sách" });
  await waitFor(() => expect(other).toHaveAttribute("aria-disabled", "true"));
  await waitFor(() => expect(other).not.toHaveAttribute("aria-disabled", "true"));
});

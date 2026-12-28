import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, it } from "vitest";
import { CORE, renderAt, serve } from "../helpers";
import { server } from "../setup";
import { detail, problem, TRADES_URL, TRADING, trade } from "./support";

const UNKNOWN_ID = "00000000-0000-4000-8000-000000000009";
const PATH = "/hub/trading/journal";

function page(items: unknown[], next_cursor: string | null = null) {
  return HttpResponse.json({ items, next_cursor });
}

it("shows unknown trades in red at the top of the journal", async () => {
  serve([CORE, TRADING]);
  // The unknown trade is older than the first page: only the status filter finds it.
  const unknown = trade({ id: UNKNOWN_ID, symbol: "ETHUSDT", status: "unknown" });
  server.use(
    http.get(TRADES_URL, ({ request }) =>
      new URL(request.url).searchParams.get("status") === "unknown"
        ? page([unknown])
        : page([trade()]),
    ),
  );

  renderAt(PATH);

  await screen.findByText("BTCUSDT");
  // The unknown list is a second query: wait for its row, or the check races it.
  await screen.findByText("ETHUSDT");
  const first = (await screen.findAllByRole("row"))[1] as HTMLElement;
  expect(first).toHaveTextContent("ETHUSDT");
  expect(first).toHaveTextContent("Không rõ, cần kiểm tra");
  expect(first).toHaveClass("trade--unknown");
});

it("opens trade events on row click", async () => {
  serve([CORE, TRADING]);
  server.use(
    http.get(TRADES_URL, ({ request }) =>
      new URL(request.url).searchParams.has("status") ? page([]) : page([trade()]),
    ),
    http.get(`${TRADES_URL}/:id`, () =>
      HttpResponse.json(
        detail({
          events: [{ at: "2026-12-22T09:15:00Z", kind: "risk", detail: { qty: "0.002" } }],
        }),
      ),
    ),
  );
  renderAt(PATH);

  await userEvent.click(await screen.findByText("BTCUSDT"));

  const events = await screen.findByRole("list", { name: "Các bước của lệnh" });
  expect(within(events).getByText("Kiểm rủi ro")).toBeInTheDocument();
  expect(events).toHaveTextContent("qty: 0.002");
});

it("filters by status and loads the next page", async () => {
  serve([CORE, TRADING]);
  const asked: string[] = [];
  server.use(
    http.get(TRADES_URL, ({ request }) => {
      const params = new URL(request.url).searchParams;
      asked.push(`${params.get("status") ?? ""}:${params.get("cursor") ?? ""}`);
      if (params.get("status") === "unknown") return page([]);
      if (params.get("status") === "open") return page([trade({ status: "open" })], "next");
      return page([]);
    }),
  );
  renderAt(PATH);
  await screen.findByText("Chưa có lệnh nào.");

  await userEvent.selectOptions(screen.getByLabelText("Trạng thái"), "open");
  await userEvent.click(await screen.findByRole("button", { name: "Tải thêm" }));

  await expect.poll(() => asked).toContain("open:next");
});

it("says that the journal could not be loaded, not that it is empty", async () => {
  serve([CORE, TRADING]);
  server.use(http.get(TRADES_URL, () => problem("internal", 500)));

  renderAt(PATH);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tải được nhật ký");
  expect(screen.queryByText("Chưa có lệnh nào.")).not.toBeInTheDocument();
});

it("says that the journal is loading", async () => {
  serve([CORE, TRADING]);
  server.use(http.get(TRADES_URL, () => new Promise<never>(() => undefined)));

  renderAt(PATH);

  expect(await screen.findByText("Đang tải nhật ký…")).toBeInTheDocument();
});

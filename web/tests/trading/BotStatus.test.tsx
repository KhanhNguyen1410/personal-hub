import { screen, within } from "@testing-library/react";
import { http } from "msw";
import { expect, it } from "vitest";
import type { Account } from "../../src/modules/trading/api";
import { renderAt } from "../helpers";
import { server } from "../setup";
import { ACCOUNT_URL, account, problem, serveAccount } from "./support";

const PATH = "/hub/trading/journal";
const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

async function label(initial: Account) {
  serveAccount(initial);
  renderAt(PATH);
  return screen.findByRole("link", { name: /^(Bot|Đang dừng)/ });
}

it("says that the bot runs, and leads to the account", async () => {
  const link = await label(account({ snapshot_at: minutesAgo(1) }));

  expect(link).toHaveTextContent("Bot đang chạy");
  expect(link).toHaveAttribute("href", "/hub/trading/account");
  // A switch here would be the kill switch, and that closes every position.
  expect(within(link).queryByRole("switch")).not.toBeInTheDocument();
});

it("says that trading is halted, even when the worker is silent too", async () => {
  const halted = { halted: true, halted_at: minutesAgo(90) };

  expect(await label(account({ snapshot_at: minutesAgo(60) }, halted))).toHaveTextContent(
    "Đang dừng giao dịch",
  );
});

it.each([null, minutesAgo(10)])("does not call a silent worker running (%s)", async (at) => {
  expect(await label(account({ snapshot_at: at }))).toHaveTextContent("Bot không phản hồi");
});

it("does not guess when the account cannot be read", async () => {
  serveAccount();
  server.use(http.get(ACCOUNT_URL, () => problem("internal", 500)));

  renderAt(PATH);

  expect(await screen.findByRole("link", { name: "Bot: chưa rõ trạng thái" })).toBeInTheDocument();
});

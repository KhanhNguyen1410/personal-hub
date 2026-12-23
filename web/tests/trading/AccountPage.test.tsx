import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { renderAt } from "../helpers";
import { account, position, serveAccount } from "./support";

const PATH = "/hub/trading/account";

it("warns when a position has no stop loss", async () => {
  serveAccount(
    account({ positions: [position(), position({ symbol: "ETHUSDT", stop_loss: null })] }),
  );

  renderAt(PATH);

  const row = (await screen.findByText("ETHUSDT")).closest("tr") as HTMLElement;
  expect(within(row).getByText("Thiếu stop-loss")).toBeInTheDocument();
  expect(screen.getAllByText("Thiếu stop-loss")).toHaveLength(1);
});

it("shows equity and today's risk against the limits from the decimal strings", async () => {
  serveAccount();

  renderAt(PATH);

  expect(await screen.findByText("10000.5")).toBeInTheDocument();
  expect(screen.getByText("0.98% / giới hạn 3%")).toBeInTheDocument();
  expect(screen.getByText("2 / 5")).toBeInTheDocument();
  expect(screen.getByText(/Bybit testnet/)).toBeInTheDocument();
});

it("says there is no snapshot yet, and shows a gain as a gain", async () => {
  serveAccount(
    account({ snapshot_at: null, equity: null, available: null }, { day_loss_pct: "-0.012" }),
  );

  renderAt(PATH);

  expect(await screen.findByText(/Chưa có snapshot/)).toBeInTheDocument();
  expect(screen.getByText("0% (đang lãi 1.2%) / giới hạn 3%")).toBeInTheDocument();
});

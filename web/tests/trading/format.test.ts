import { expect, it } from "vitest";
import { candleTime, signed } from "../../src/modules/trading/format";

it.each([
  ["1.2300", "+1.23"],
  ["-0.50", "-0.5"],
  ["0.000", "0"],
  ["-0.00", "0"],
  [null, "—"],
])("writes the sign of %s, so that the colour is not the only hint", (value, text) => {
  expect(signed(value)).toBe(text);
});

it("writes the time of a candle in Vietnam", () => {
  expect(candleTime("2026-12-31T18:05:00Z")).toBe("01:05 01/01");
});

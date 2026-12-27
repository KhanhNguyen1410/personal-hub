import { expect, test } from "vitest";
import { dayHeading, momentText, vietnamDay, whenText } from "../src/hub/time";

test("the day is the one in Vietnam, not the one in UTC", () => {
  const lateOnFriday = new Date("2026-12-25T23:30:00Z");

  expect(dayHeading(lateOnFriday)).toBe("Thứ Bảy, 26 tháng 12");
  expect(vietnamDay(lateOnFriday)).toBe("2026-12-26");
});

test.each([
  ["2026-12-27T12:40:00Z", "Hôm nay, 19:40"],
  ["2026-12-26T16:59:00Z", "Hôm qua"],
  ["2026-12-23T03:00:00Z", "23 tháng 12"],
  ["2025-12-23T03:00:00Z", "23 tháng 12, 2025"],
])("%s reads as %s", (at, text) => {
  expect(whenText(at, new Date("2026-12-27T13:00:00Z"))).toBe(text);
});

test.each([
  ["2026-12-27T12:40:00Z", "Hôm nay, 19:40"],
  ["2026-12-26T12:40:00Z", "Hôm qua, 19:40"],
  ["2025-12-23T03:00:00Z", "23 tháng 12, 2025, 10:00"],
])("the moment %s reads as %s, always with its hour", (at, text) => {
  expect(momentText(at, new Date("2026-12-27T13:00:00Z"))).toBe(text);
});

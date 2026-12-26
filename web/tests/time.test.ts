import { expect, test } from "vitest";
import { dayHeading, vietnamDay } from "../src/hub/time";

test("the day is the one in Vietnam, not the one in UTC", () => {
  const lateOnFriday = new Date("2026-12-25T23:30:00Z");

  expect(dayHeading(lateOnFriday)).toBe("Thứ Bảy, 26 tháng 12");
  expect(vietnamDay(lateOnFriday)).toBe("2026-12-26");
});

import { expect, test } from "vitest";
import { dueText } from "../../src/modules/learning/board";
import { task } from "./support";

test.each([
  ["2026-12-27", "todo", "Hạn hôm nay"],
  ["2026-12-31", "todo", "Hạn 31/12"],
  ["2027-01-02", "todo", "Hạn 02/01/2027"],
  ["2026-12-26", "doing", "Quá hạn từ 26/12"],
  ["2026-12-26", "done", "Hạn 26/12"],
] as const)("due %s, %s, reads as %s", (due_date, status, text) => {
  expect(dueText(task({ due_date, status }), "2026-12-27")).toBe(text);
});

test("a task without a date says nothing about it", () => {
  expect(dueText(task(), "2026-12-27")).toBeNull();
});

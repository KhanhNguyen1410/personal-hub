import { expect, test } from "vitest";
import type { Task } from "../../src/modules/learning/api";
import { afterIdAt } from "../../src/modules/learning/ordering";

const card = (id: string): Task => ({
  id,
  title: id,
  description: "",
  status: "todo",
  due_date: null,
  version: 1,
  created_at: "2026-12-19T09:00:00Z",
  updated_at: "2026-12-19T09:00:00Z",
});
const [a, b, c] = ["a", "b", "c"].map(card) as [Task, Task, Task];

test("dropping first in a column has no anchor", () => {
  expect(afterIdAt([a, b, c], 0, "c")).toBeNull();
  expect(afterIdAt([], 0, "x")).toBeNull();
});

test("moving down inside a column skips the dragged card", () => {
  // Without the dragged card the column is [b, c]; index 2 means "after c".
  expect(afterIdAt([a, b, c], 2, "a")).toBe("c");
});

test("moving up inside a column anchors on the card above the new place", () => {
  expect(afterIdAt([a, b, c], 1, "c")).toBe("a");
});

test("dropping into another column anchors on the card above", () => {
  expect(afterIdAt([a, b], 1, "z")).toBe("a");
  expect(afterIdAt([a, b], 2, "z")).toBe("b");
});

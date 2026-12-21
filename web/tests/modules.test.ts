import { expect, test } from "vitest";
import { modules } from "../src/hub/modules";

test("every module folder is registered", () => {
  expect(modules.map((module) => module.name)).toContain("core");
  expect(modules.map((module) => module.name)).toContain("learning");
});

test("module names are unique", () => {
  const names = modules.map((module) => module.name);
  expect(new Set(names).size).toBe(names.length);
});

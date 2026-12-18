import { expect, test } from "vitest";
import {
  readEnvironment,
  type SceneEnvironment,
  shouldRender3D,
} from "../src/components/scene-gate";

test.each<[SceneEnvironment, boolean]>([
  [{ webgl: false, reducedMotion: false }, false],
  [{ webgl: true, reducedMotion: true }, false],
  [{ webgl: true, reducedMotion: false, deviceMemory: 2 }, false],
  [{ webgl: true, reducedMotion: false, deviceMemory: 8 }, true],
  [{ webgl: true, reducedMotion: false }, true], // Safari/Firefox do not report deviceMemory
])("shouldRender3D(%o) is %s", (env, expected) => {
  expect(shouldRender3D(env)).toBe(expected);
});

test("readEnvironment reports no WebGL when the browser has none", () => {
  const fakeWindow = {
    matchMedia: () => ({ matches: true }),
    document: { createElement: () => ({ getContext: () => null }) },
  } as unknown as Window;

  expect(readEnvironment(fakeWindow, { deviceMemory: 4 } as unknown as Navigator)).toEqual({
    webgl: false,
    reducedMotion: true,
    deviceMemory: 4,
  });
});

test("readEnvironment treats a throwing getContext as no WebGL", () => {
  const fakeWindow = {
    matchMedia: () => ({ matches: false }),
    document: {
      createElement: () => ({
        getContext: () => {
          throw new Error("blocked");
        },
      }),
    },
  } as unknown as Window;

  expect(readEnvironment(fakeWindow, {} as Navigator).webgl).toBe(false);
});

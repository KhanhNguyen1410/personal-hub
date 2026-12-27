import { type BufferGeometry, Mesh } from "three";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { buildHero } from "../src/scene/hero";
import { mount } from "../src/scene/mount";
import { disposeTree } from "../src/scene/toon";

const renderer = vi.hoisted(() => ({
  broken: false,
  setPixelRatio: vi.fn(),
  setSize: vi.fn(),
  render: vi.fn(),
  dispose: vi.fn(),
}));

vi.mock("three", async (original) => ({
  ...(await original<typeof import("three")>()),
  // Node has no WebGL: everything but the drawing itself is the real three.
  WebGLRenderer: class {
    constructor() {
      if (renderer.broken) throw new Error("no WebGL");
      Object.assign(this, renderer);
    }
  },
}));

const canvas = { clientWidth: 980, clientHeight: 860 } as HTMLCanvasElement;
let frames: FrameRequestCallback[];
let seen: (visible: boolean) => void;
const motion = { matches: false, onChange: () => {} };

beforeEach(() => {
  vi.clearAllMocks();
  renderer.broken = false;
  motion.matches = false;
  frames = [];
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal("devicePixelRatio", 3);
  vi.stubGlobal("innerWidth", 1000);
  vi.stubGlobal("innerHeight", 1000);
  vi.stubGlobal("requestAnimationFrame", (next: FrameRequestCallback) => frames.push(next));
  vi.stubGlobal("cancelAnimationFrame", () => {
    frames = [];
  });
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return motion.matches;
    },
    addEventListener: (_: string, listener: () => void) => {
      motion.onChange = listener;
    },
    removeEventListener: () => {
      motion.onChange = () => {};
    },
  }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
        seen = (isIntersecting) => callback([{ isIntersecting }]);
      }
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => vi.unstubAllGlobals());

function nextFrame() {
  const due = frames;
  frames = [];
  for (const frame of due) frame(performance.now());
}

test("mount gives null when there is no WebGL", () => {
  renderer.broken = true;

  expect(mount(canvas)).toBeNull();
});

test("the first picture is drawn at once, and sharp screens are capped at twice the pixels", () => {
  mount(canvas);

  expect(renderer.render).toHaveBeenCalled();
  expect(renderer.setPixelRatio).toHaveBeenLastCalledWith(2);
  expect(renderer.setSize).toHaveBeenLastCalledWith(980, 860, false);
});

test("it draws frame after frame, but only while it is on the screen", () => {
  mount(canvas);
  renderer.render.mockClear();

  nextFrame();
  nextFrame();
  expect(renderer.render).toHaveBeenCalledTimes(2);

  seen(false);
  expect(frames).toEqual([]);
  seen(true);
  nextFrame();
  expect(renderer.render).toHaveBeenCalledTimes(3);
});

test("asking for less motion while it runs stops the movement", () => {
  mount(canvas);

  motion.matches = true;
  motion.onChange();

  expect(frames).toEqual([]);
});

test("stop ends the frames and gives the memory of the graphics card back", () => {
  const running = mount(canvas);
  const scene = renderer.render.mock.calls[0]?.[0] as Mesh;
  const kept = new Set<BufferGeometry>();
  scene.traverse((node) => {
    if (node instanceof Mesh) kept.add(node.geometry);
  });
  for (const geometry of kept) geometry.addEventListener("dispose", () => kept.delete(geometry));
  expect(kept.size).toBeGreaterThan(20);

  running?.stop();

  expect(kept.size).toBe(0);
  expect(frames).toEqual([]);
  expect(renderer.dispose).toHaveBeenCalledOnce();
});

test("the cape waves, and each new edge replaces the old one", () => {
  const hero = buildHero();
  const edge = hero.cape.edge.geometry;
  const old = vi.fn();
  edge.addEventListener("dispose", old);
  const before = [...hero.cape.cloth.geometry.getAttribute("position").array];

  hero.cape.wave(1);

  expect([...hero.cape.cloth.geometry.getAttribute("position").array]).not.toEqual(before);
  expect(old).toHaveBeenCalledOnce();
  disposeTree(hero.body);
});

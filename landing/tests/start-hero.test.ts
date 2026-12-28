import { expect, test, vi } from "vitest";
import type { SceneEnvironment } from "../src/components/scene-gate";
import { startHero } from "../src/components/start-hero";

const STRONG: SceneEnvironment = { webgl: true, reducedMotion: false, deviceMemory: 8 };
const canvas = new EventTarget() as HTMLCanvasElement;

function scene(running: { stop(): void } | null = { stop: vi.fn() }) {
  const mount = vi.fn(() => running);
  return { mount, load: vi.fn(async () => ({ mount })), onLive: vi.fn() };
}

test("draws the scene, then says it is live", async () => {
  const { mount, load, onLive } = scene();

  startHero(canvas, STRONG, load, onLive);

  await vi.waitFor(() => expect(onLive).toHaveBeenCalledExactlyOnceWith(true));
  expect(mount).toHaveBeenCalledWith(canvas);
});

test("with less motion three is not even loaded", () => {
  const { load, onLive } = scene();

  startHero(canvas, { ...STRONG, reducedMotion: true }, load, onLive)();

  expect(load).not.toHaveBeenCalled();
});

test("the picture stays when the scene cannot be drawn", async () => {
  const { mount, load, onLive } = scene(null);

  const stop = startHero(canvas, STRONG, load, onLive);
  await vi.waitFor(() => expect(mount).toHaveBeenCalled());
  stop();

  expect(onLive).not.toHaveBeenCalled();
});

test("the picture stays when three cannot be downloaded", async () => {
  const { onLive } = scene();
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

  startHero(canvas, STRONG, () => Promise.reject(new Error("offline")), onLive);

  await vi.waitFor(() => expect(warn).toHaveBeenCalled());
  expect(onLive).not.toHaveBeenCalled();
  warn.mockRestore();
});

test("leaving the page stops the scene", async () => {
  const running = { stop: vi.fn() };
  const { load, onLive } = scene(running);
  const stop = startHero(canvas, STRONG, load, onLive);
  await vi.waitFor(() => expect(onLive).toHaveBeenCalled());

  stop();

  expect(running.stop).toHaveBeenCalledOnce();
});

test("leaving while three still loads draws nothing", async () => {
  const { mount, load, onLive } = scene();

  startHero(canvas, STRONG, load, onLive)();
  await load.mock.results[0]?.value;
  await Promise.resolve();

  expect(mount).not.toHaveBeenCalled();
});

test("the picture comes back while the graphics card has dropped the drawing", async () => {
  const { load, onLive } = scene();
  const stop = startHero(canvas, STRONG, load, onLive);
  await vi.waitFor(() => expect(onLive).toHaveBeenCalled());

  canvas.dispatchEvent(new Event("webglcontextlost"));
  expect(onLive).toHaveBeenLastCalledWith(false);
  canvas.dispatchEvent(new Event("webglcontextrestored"));
  expect(onLive).toHaveBeenLastCalledWith(true);

  stop();
  onLive.mockClear();
  canvas.dispatchEvent(new Event("webglcontextlost"));
  expect(onLive).not.toHaveBeenCalled();
});

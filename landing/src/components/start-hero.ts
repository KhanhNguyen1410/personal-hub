import type { RunningScene } from "../scene/mount";
import { type SceneEnvironment, shouldRender3D } from "./scene-gate";

type LoadScene = () => Promise<{ mount(canvas: HTMLCanvasElement): RunningScene | null }>;

/**
 * Load the scene and draw it, if this visitor gets one. Returns what to call on leaving.
 * LEARN: `load` là hàm chứ không phải module, nên máy yếu không bao giờ tải three. Không có React ở
 * đây, nên test được cả vòng đời mà không cần DOM.
 */
export function startHero(
  canvas: HTMLCanvasElement,
  environment: SceneEnvironment,
  load: LoadScene,
  onLive: (live: boolean) => void,
): () => void {
  let running: RunningScene | null = null;
  let left = false;
  // Điện thoại có thể thu lại GPU bất cứ lúc nào, để lại canvas trống. three tự vẽ tiếp khi được trả
  // lại; trong lúc đó thì hiện ảnh.
  const onLost = () => onLive(false);
  const onRestored = () => onLive(true);

  async function run(): Promise<void> {
    const { mount } = await load();
    // WATCH: người xem có thể rời trang trong lúc đang tải. Mount lúc này thì không ai gọi stop().
    if (left) return;
    running = mount(canvas);
    if (!running) return;
    canvas.addEventListener("webglcontextlost", onLost);
    canvas.addEventListener("webglcontextrestored", onRestored);
    onLive(true);
  }

  if (shouldRender3D(environment)) {
    run().catch((error: unknown) => console.warn("The 3D hero did not start:", error));
  }
  return () => {
    left = true;
    canvas.removeEventListener("webglcontextlost", onLost);
    canvas.removeEventListener("webglcontextrestored", onRestored);
    running?.stop();
  };
}

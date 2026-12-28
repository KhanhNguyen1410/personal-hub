import {
  AmbientLight,
  DirectionalLight,
  Group,
  PerspectiveCamera,
  Scene,
  WebGLRenderer,
} from "three";
import { buildHero } from "./hero";
import { disposeTree } from "./toon";

export interface RunningScene {
  stop(): void;
}

const POSE = { x: 0.12, y: 0.3, z: -0.3 };
const MAX_PIXEL_RATIO = 2;
const MS_PER_SECOND = 1000;
// Each frame goes this part of the way to the pointer: quick at first, then ever slower.
const FOLLOW = 0.07;

function createRenderer(canvas: HTMLCanvasElement): WebGLRenderer | null {
  try {
    return new WebGLRenderer({ canvas, alpha: true, antialias: true });
  } catch {
    // No WebGL, or the browser has given out all its contexts: the caller keeps the picture.
    return null;
  }
}

function buildScene() {
  const scene = new Scene();
  scene.add(new AmbientLight(0xffffff, 1.1));
  const sun = new DirectionalLight(0xffffff, 2.4);
  sun.position.set(3, 5, 6);
  scene.add(sun);
  const hero = buildHero();
  hero.body.position.y = 0.1;
  const pivot = new Group();
  pivot.add(hero.body);
  scene.add(pivot);
  const camera = new PerspectiveCamera(30, 1, 0.1, 50);
  camera.position.set(0.25, 0.2, 12.2);

  /** `x` and `y` are where he looks, from -1 to 1. */
  function pose(time: number, { x, y }: { x: number; y: number }): void {
    pivot.rotation.set(POSE.x + y * 0.25, POSE.y + x * 0.7, POSE.z - x * 0.08);
    pivot.position.y = Math.sin(time * 1.3) * 0.09;
    hero.head.rotation.y = -0.2 + x * 0.4;
    hero.cape.wave(time);
  }
  return { scene, camera, pose };
}

/** Draw the hero on this canvas until `stop()`; null when the browser cannot. */
export function mount(canvas: HTMLCanvasElement): RunningScene | null {
  const renderer = createRenderer(canvas);
  if (!renderer) return null;
  const { scene, camera, pose } = buildScene();
  const lessMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const started = performance.now();
  const pointer = { x: 0, y: 0 };
  const look = { x: 0, y: 0 };
  let onScreen = true;
  let frame = 0;

  function draw(): void {
    look.x += (pointer.x - look.x) * FOLLOW;
    look.y += (pointer.y - look.y) * FOLLOW;
    pose(lessMotion.matches ? 0 : (performance.now() - started) / MS_PER_SECOND, look);
    renderer?.render(scene, camera);
  }
  function loop(): void {
    draw();
    frame = requestAnimationFrame(loop);
  }
  // LEARN: requestAnimationFrame tự ngủ khi tab ẩn, nhưng không ngủ khi canvas trôi khỏi màn hình.
  // Cuộn xuống đọc chữ mà GPU vẫn vẽ là tốn pin vô ích, nên tự dừng.
  function sync(): void {
    cancelAnimationFrame(frame);
    if (lessMotion.matches) draw();
    else if (onScreen) frame = requestAnimationFrame(loop);
  }
  function resize(): void {
    const { clientWidth: width, clientHeight: height } = canvas;
    if (!width || !height) return;
    renderer?.setPixelRatio(Math.min(MAX_PIXEL_RATIO, devicePixelRatio));
    renderer?.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    // Setting the size clears the canvas; do not wait for the next frame.
    draw();
  }
  function follow(event: PointerEvent): void {
    pointer.x = (event.clientX / innerWidth - 0.5) * 2;
    pointer.y = (event.clientY / innerHeight - 0.5) * 2;
  }

  const sizes = new ResizeObserver(resize);
  const visibility = new IntersectionObserver((entries) => {
    onScreen = entries.at(-1)?.isIntersecting ?? true;
    sync();
  });
  resize();
  sizes.observe(canvas);
  visibility.observe(canvas);
  window.addEventListener("pointermove", follow);
  lessMotion.addEventListener("change", sync);
  sync();

  return {
    stop() {
      cancelAnimationFrame(frame);
      sizes.disconnect();
      visibility.disconnect();
      window.removeEventListener("pointermove", follow);
      lessMotion.removeEventListener("change", sync);
      disposeTree(scene);
      renderer.dispose();
    },
  };
}

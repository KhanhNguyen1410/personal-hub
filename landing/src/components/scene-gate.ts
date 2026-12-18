export interface SceneEnvironment {
  webgl: boolean;
  reducedMotion: boolean;
  /** GB, rounded down; only Chromium reports it. */
  deviceMemory?: number;
}

const MIN_DEVICE_MEMORY_GB = 4;

/** Whether this visitor gets the 3D scene; everyone else keeps the 2D picture (spec 12.4). */
export function shouldRender3D(env: SceneEnvironment): boolean {
  if (!env.webgl || env.reducedMotion) return false;
  // Safari và Firefox không báo deviceMemory: coi như đủ mạnh, đừng phạt họ.
  return env.deviceMemory === undefined || env.deviceMemory >= MIN_DEVICE_MEMORY_GB;
}

function hasWebGL(win: Window): boolean {
  try {
    return win.document.createElement("canvas").getContext("webgl2") !== null;
  } catch {
    return false;
  }
}

export function readEnvironment(win: Window, nav: Navigator): SceneEnvironment {
  const memory = (nav as Navigator & { deviceMemory?: number }).deviceMemory;
  return {
    webgl: hasWebGL(win),
    reducedMotion: win.matchMedia("(prefers-reduced-motion: reduce)").matches,
    deviceMemory: memory,
  };
}

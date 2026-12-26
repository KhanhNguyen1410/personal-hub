import type { AnyRoute } from "@tanstack/react-router";
import type { Tone } from "./ui/HexIcon";

/**
 * What a service's frontend gives the Hub. Adding a service = adding a folder
 * `src/modules/<name>/` whose `index.ts` default-exports one of these (G1: no edit to the shell).
 */
export interface HubModule {
  name: string;
  /** Colour of its icon in the menu; without one it gets the neutral icon. */
  tone?: Tone;
  routes: (parent: AnyRoute) => AnyRoute[];
}

// LEARN: import.meta.glob là của Vite: gom mọi `modules/*/index.ts` lúc build, nên shell không
// phải liệt kê module nào. JAVA≈: giống component scan của Spring.
const found = import.meta.glob<HubModule>("../modules/*/index.ts", {
  eager: true,
  import: "default",
});

export const modules: HubModule[] = Object.values(found);

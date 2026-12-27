import { useEffect, useRef, useState } from "react";
import { readEnvironment } from "./scene-gate";
import { startHero } from "./start-hero";

interface Picture {
  src: string;
  width: number;
  height: number;
}

/** The picture of the hero is in the HTML; the drawing that moves takes its place once it runs. */
export default function HeroScene({ still }: { still: Picture }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [live, setLive] = useState(false);

  useEffect(() => {
    if (!canvas.current) return;
    const environment = readEnvironment(window, navigator);
    return startHero(
      canvas.current,
      environment,
      () => import("../scene/mount"),
      () => setLive(true),
    );
  }, []);

  return (
    <div className="stage" data-live={live}>
      {/* Ẩn bằng opacity, không bỏ khỏi trang: trình đọc màn hình vẫn đọc được mô tả. */}
      <img
        {...still}
        alt="Siêu anh hùng áo xanh ngọc, áo choàng vàng, đang bay lên với nắm đấm giơ cao"
        fetchPriority="high"
      />
      {/* biome-ignore lint/a11y/noAriaHiddenOnFocusable: a canvas without tabindex takes no focus. */}
      <canvas ref={canvas} aria-hidden="true" />
    </div>
  );
}

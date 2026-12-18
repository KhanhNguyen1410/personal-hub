import { lazy, Suspense, useEffect, useState } from "react";
import { readEnvironment, shouldRender3D } from "./scene-gate";

// LEARN: lazy() tách three (~vài trăm KB) thành chunk riêng; máy yếu không bao giờ tải nó,
// vì cổng `shouldRender3D` chạy trước khi import.
const Scene3D = lazy(() => import("./Scene3D"));

export default function HeroScene() {
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    setEnabled(shouldRender3D(readEnvironment(window, navigator)));
  }, []);

  if (!enabled) return null;
  return (
    <div className="scene" aria-hidden="true">
      <Suspense fallback={null}>
        <Scene3D />
      </Suspense>
    </div>
  );
}

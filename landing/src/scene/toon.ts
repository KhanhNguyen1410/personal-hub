import {
  BackSide,
  type BufferGeometry,
  DataTexture,
  LatheGeometry,
  type Material,
  Mesh,
  MeshBasicMaterial,
  MeshToonMaterial,
  NearestFilter,
  type Object3D,
  type Side,
  SphereGeometry,
  Vector2,
  Vector3,
} from "three";

export const COLORS = {
  ink: 0x1b1f4b,
  teal: 0x14b3a0,
  tealDark: 0x0b7f7a,
  saffron: 0xffc02a,
  cream: 0xfff6e2,
  skin: 0xf0b088,
  hair: 0x2c3170,
  white: 0xffffff,
};

const OUTLINE = 0.028;
const CAP_STEPS = 10;
const TUBE_STEPS = 12;
// The end of a profile must not reach radius 0: the triangles there would have no area.
const MIN_RADIUS = 1e-4;

export type Point = readonly [x: number, y: number, z: number];
export const vec = ([x, y, z]: Point) => new Vector3(x, y, z);

// LEARN: ba mức sáng thay cho chuyển màu liên tục. Shader lấy độ sáng làm toạ độ tra vào ảnh rộng 3
// điểm này; NearestFilter cấm nội suy, nên mép bóng sắc như tranh in.
const SHADES = new Uint8Array([120, 120, 120, 255, 205, 205, 205, 255, 255, 255, 255, 255]);
function shadeRamp(): DataTexture {
  const ramp = new DataTexture(SHADES, 3, 1);
  ramp.magFilter = NearestFilter;
  ramp.minFilter = NearestFilter;
  ramp.needsUpdate = true;
  return ramp;
}

/**
 * The ink line around a shape: the same shape, grown along its normals and seen from the inside.
 * LEARN: BackSide chỉ vẽ mặt quay lưng lại, nên phần phình ra chỉ ló ở mép. Phình trong vertex
 * shader, vì phóng to bằng `scale` thì chỗ xa tâm sẽ dày hơn chỗ gần.
 */
function inkLine(width: number): MeshBasicMaterial {
  const material = new MeshBasicMaterial({ color: COLORS.ink, side: BackSide });
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader.replace(
      "#include <begin_vertex>",
      `vec3 transformed = position + normalize(normal) * ${width.toFixed(4)};`,
    );
  };
  // WATCH: three dùng lại shader của vật liệu cùng loại. Thiếu khoá này thì mọi nét mực dày như nhau.
  material.customProgramCacheKey = () => `ink${width}`;
  return material;
}

interface ShapeOptions {
  /** 0 draws no ink line. */
  outline?: number;
}
interface SphereOptions extends ShapeOptions {
  at: Point;
  scale?: Point;
}
interface LimbOptions extends ShapeOptions {
  radii: readonly [from: number, to: number];
  /** How much thicker it is in the middle. */
  bulge?: number;
}

/** Half a circle each end and a bulging line between: turned around, it is a limb. */
function limbProfile(length: number, { radii: [from, to], bulge = 0 }: LimbOptions): Vector2[] {
  const cap = (radius: number, base: number, start: number) =>
    Array.from({ length: CAP_STEPS + 1 }, (_, i) => {
      const angle = start + ((i / CAP_STEPS) * Math.PI) / 2;
      return new Vector2(
        Math.max(MIN_RADIUS, radius * Math.cos(angle)),
        base + radius * Math.sin(angle),
      );
    });
  const side = Array.from({ length: TUBE_STEPS - 1 }, (_, i) => {
    const u = (i + 1) / TUBE_STEPS;
    return new Vector2(from + (to - from) * u + bulge * Math.sin(Math.PI * u), length * u);
  });
  return [...cap(from, 0, -Math.PI / 2), ...side, ...cap(to, length, 0)];
}

/** The pencils of one drawing. It keeps one material per colour, so that three switches less. */
export function toonKit() {
  const ramp = shadeRamp();
  const paints = new Map<number, MeshToonMaterial>();
  const inks = new Map<number, MeshBasicMaterial>();

  function paint(color: number, side?: Side): MeshToonMaterial {
    if (side !== undefined) return new MeshToonMaterial({ color, gradientMap: ramp, side });
    const known = paints.get(color) ?? new MeshToonMaterial({ color, gradientMap: ramp });
    paints.set(color, known);
    return known;
  }

  function ink(width: number): MeshBasicMaterial {
    const known = inks.get(width) ?? inkLine(width);
    inks.set(width, known);
    return known;
  }

  function shape(
    geometry: BufferGeometry,
    color: number,
    parent: Object3D,
    { outline = OUTLINE }: ShapeOptions = {},
  ): Mesh {
    const mesh = new Mesh(geometry, paint(color));
    if (outline) mesh.add(new Mesh(geometry, ink(outline)));
    parent.add(mesh);
    return mesh;
  }

  function sphere(radius: number, color: number, parent: Object3D, options: SphereOptions): Mesh {
    const mesh = shape(new SphereGeometry(radius, 36, 26), color, parent, options);
    mesh.position.set(...options.at);
    if (options.scale) mesh.scale.set(...options.scale);
    return mesh;
  }

  function limb(ends: [Vector3, Vector3], color: number, parent: Object3D, options: LimbOptions) {
    const [from, to] = ends;
    const profile = limbProfile(from.distanceTo(to), options);
    const mesh = shape(new LatheGeometry(profile, 28), color, parent, options);
    mesh.position.copy(from);
    mesh.quaternion.setFromUnitVectors(vec([0, 1, 0]), to.clone().sub(from).normalize());
    return mesh;
  }

  return { paint, shape, sphere, limb };
}

export type ToonKit = ReturnType<typeof toonKit>;

/**
 * Give back what a drawing holds on the graphics card.
 * WATCH: bộ gom rác chỉ thấy object JavaScript. Bộ đệm trên GPU phải tự trả bằng `dispose()`.
 * JAVA≈: `close()` của tài nguyên ngoài heap.
 */
export function disposeTree(root: Object3D): void {
  root.traverse((node) => {
    if (!(node instanceof Mesh)) return;
    const mesh = node as Mesh<BufferGeometry, Material>;
    mesh.geometry.dispose();
    if (mesh.material instanceof MeshToonMaterial) mesh.material.gradientMap?.dispose();
    mesh.material.dispose();
  });
}

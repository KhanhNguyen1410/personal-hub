import {
  BufferGeometry,
  CatmullRomCurve3,
  DoubleSide,
  type Group,
  Mesh,
  MeshBasicMaterial,
  PlaneGeometry,
  TubeGeometry,
  Vector3,
} from "three";
import { COLORS, type ToonKit } from "./toon";

const COLUMNS = 22;
const ROWS = 30;
const EDGE_POINTS = 110;
const EDGE_RADIUS = 0.026;
const EDGE_SIDES = 6;

const { sin, cos, abs, PI } = Math;

/** Where the cloth is: `u` across it (-0.5 to 0.5), `v` down from the shoulders (0 to 1). */
function clothAt(u: number, v: number, time: number): [number, number, number] {
  const width = 1.15 + v * 2.1;
  const sweep = v * v;
  const twist = v * 1.05;
  return [
    u * width * cos(twist) + sweep * 2 + sin(time * 1.6 + v * 5) * 0.1 * v,
    1.12 +
      u * width * sin(twist) -
      v * 2.3 +
      sweep * 1.25 +
      cos(u * PI) * 0.06 * (1 - v) +
      sin(time * 2 + u * 4 + v * 3) * 0.05 * v,
    -0.3 -
      v * 1.2 -
      sin(u * 13 + v * 2.6 + time * 2.2) * 0.13 * v -
      sin(v * 7 - time * 3) * 0.1 * v +
      abs(u) * 0.45 * (1 - v),
  ];
}

const indexOf = (column: number, row: number) => row * (COLUMNS + 1) + column;

/** Down one side, along the hem, up the other side. The shoulders need no line. */
function edgeIndices(): number[] {
  const path: number[] = [];
  for (let row = 0; row <= ROWS; row += 3) path.push(indexOf(0, row));
  for (let column = 2; column <= COLUMNS; column += 2) path.push(indexOf(column, ROWS));
  for (let row = ROWS - 3; row >= 0; row -= 3) path.push(indexOf(COLUMNS, row));
  return path;
}

export function buildCape(kit: ToonKit, body: Group) {
  const geometry = new PlaneGeometry(1, 1, COLUMNS, ROWS);
  const cloth = new Mesh(geometry, kit.paint(COLORS.saffron, DoubleSide));
  // A sheet has no inside, so the ink line of the solid shapes does not work on it: draw a cord.
  const edge = new Mesh<BufferGeometry>(
    new BufferGeometry(),
    new MeshBasicMaterial({ color: COLORS.ink }),
  );
  const path = edgeIndices();
  body.add(cloth, edge);

  function wave(time: number): void {
    const points = geometry.getAttribute("position");
    for (let row = 0; row <= ROWS; row++) {
      for (let column = 0; column <= COLUMNS; column++) {
        const [x, y, z] = clothAt(column / COLUMNS - 0.5, row / ROWS, time);
        points.setXYZ(indexOf(column, row), x, y, z);
      }
    }
    points.needsUpdate = true;
    geometry.computeVertexNormals();

    const curve = new CatmullRomCurve3(
      path.map((index) => new Vector3().fromBufferAttribute(points, index)),
      false,
      "centripetal",
    );
    // WATCH: mỗi khung hình một ống mới. Quên dispose cái cũ là rò bộ nhớ GPU 60 lần mỗi giây.
    edge.geometry.dispose();
    edge.geometry = new TubeGeometry(curve, EDGE_POINTS, EDGE_RADIUS, EDGE_SIDES);
  }

  wave(0);
  return { cloth, edge, wave };
}

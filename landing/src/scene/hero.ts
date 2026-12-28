import {
  BoxGeometry,
  ConeGeometry,
  CylinderGeometry,
  DoubleSide,
  Group,
  LatheGeometry,
  Mesh,
  MeshBasicMaterial,
  SphereGeometry,
  SplineCurve,
  TorusGeometry,
  Vector2,
  type Vector3,
} from "three";
import { buildCape } from "./cape";
import { COLORS, type Point, type ToonKit, toonKit, vec } from "./toon";

// Every measure here is of the design (`docs/design/personal-hub-design/assets/3d/hero-scene.js`):
// the hero is about 5 units tall, his waist at y = -0.3. x is to the right of the screen.
const { PI } = Math;
const flat = (color: number) => new MeshBasicMaterial({ color });

const TORSO: [radius: number, y: number][] = [
  [0.02, -0.62],
  [0.36, -0.6],
  [0.45, -0.42],
  [0.4, -0.12],
  [0.43, 0.1],
  [0.58, 0.42],
  [0.68, 0.72],
  [0.62, 0.95],
  [0.4, 1.1],
  [0.2, 1.16],
  [0.02, 1.18],
];

function addTorso(kit: ToonKit, body: Group): void {
  const outline = new SplineCurve(TORSO.map(([x, y]) => new Vector2(x, y)))
    .getPoints(60)
    .map(({ x, y }) => new Vector2(Math.max(x, 1e-4), y));
  kit.shape(new LatheGeometry(outline, 44), COLORS.teal, body).scale.set(1.08, 1, 0.72);

  const belt = kit.shape(new CylinderGeometry(0.46, 0.475, 0.15, 40), COLORS.saffron, body);
  belt.position.y = -0.3;
  belt.scale.set(1.08, 1, 0.8);
  const buckle = kit.shape(new CylinderGeometry(0.13, 0.13, 0.08, 6), COLORS.cream, body, {
    outline: 0.022,
  });
  buckle.rotation.x = PI / 2;
  buckle.position.set(0, -0.3, 0.4);

  for (const x of [-0.42, 0.42]) {
    kit.sphere(0.1, COLORS.saffron, body, { at: [x, 1.02, 0.32], outline: 0.02 });
  }
}

/** The mark of the hub on his chest: a hexagon, a node in the middle joined to three others. */
function addEmblem(kit: ToonKit, body: Group): void {
  const emblem = new Group();
  emblem.position.set(0, 0.62, 0.475);
  emblem.rotation.x = -0.1;
  body.add(emblem);
  const plate = new CylinderGeometry(0.27, 0.27, 0.07, 6);
  kit.shape(plate, COLORS.saffron, emblem, { outline: 0.024 }).rotation.x = PI / 2;

  const node = (x: number, y: number, radius: number) => {
    const dot = new Mesh(new CylinderGeometry(radius, radius, 0.06, 20), flat(COLORS.ink));
    dot.rotation.x = PI / 2;
    dot.position.set(x, y, 0.03);
    emblem.add(dot);
  };
  node(0, 0, 0.07);
  for (let i = 0; i < 3; i++) {
    const angle = PI / 2 + (i * 2 * PI) / 3;
    const x = Math.cos(angle) * 0.165;
    const y = Math.sin(angle) * 0.165;
    node(x, y, 0.045);
    const link = new Mesh(new BoxGeometry(0.165, 0.032, 0.05), flat(COLORS.ink));
    link.position.set(x / 2, y / 2, 0.03);
    link.rotation.z = angle;
    emblem.add(link);
  }
}

function addEye(head: Group, side: -1 | 1): void {
  const eye = new Mesh(new SphereGeometry(0.1, 24, 16), flat(COLORS.white));
  eye.scale.set(1.05, 0.62, 0.3);
  eye.position.set(side * 0.16, 0.055, 0.4);
  eye.rotation.set(0, side * 0.36, side * 0.3);
  const rim = new Mesh(eye.geometry, flat(COLORS.ink));
  rim.scale.set(1.28, 1.4, 0.8);
  rim.position.z = -0.02;
  eye.add(rim);
  head.add(eye);
}

const TUFTS: [x: number, y: number, z: number, tilt: number][] = [
  [-0.2, 0.42, 0.22, -0.9],
  [-0.02, 0.47, 0.27, -0.6],
  [0.17, 0.44, 0.24, -0.3],
  [0.05, 0.52, 0.02, -0.5],
  [-0.15, 0.5, -0.05, -0.8],
];

function addHair(kit: ToonKit, head: Group): void {
  const cap = new Mesh(
    new SphereGeometry(0.45, 40, 20, 0, PI * 2, 0, PI * 0.42),
    kit.paint(COLORS.hair, DoubleSide),
  );
  cap.scale.set(0.98, 1.13, 1);
  cap.rotation.x = -0.42;
  head.add(cap);
  kit.sphere(0.43, COLORS.hair, head, {
    at: [0, 0.06, -0.09],
    scale: [0.98, 1.02, 0.9],
    outline: 0,
  });
  for (const [x, y, z, tilt] of TUFTS) {
    const cone = new ConeGeometry(0.15, 0.42, 16);
    const tuft = kit.shape(cone, COLORS.hair, head, { outline: 0.02 });
    tuft.position.set(x, y, z);
    tuft.rotation.set(0.35, 0, tilt);
  }
}

function addHead(kit: ToonKit, body: Group): Group {
  const neck: [Vector3, Vector3] = [vec([0, 1.05, 0]), vec([0, 1.35, 0.02])];
  kit.limb(neck, COLORS.skin, body, { radii: [0.19, 0.17], outline: 0.02 });

  const head = new Group();
  head.position.set(0, 1.72, 0.05);
  head.rotation.x = -0.12;
  body.add(head);
  kit.sphere(0.42, COLORS.skin, head, { at: [0, 0, 0], scale: [0.92, 1.08, 0.95] });
  for (const x of [-0.39, 0.39]) {
    const at: Point = [x, -0.03, -0.02];
    kit.sphere(0.1, COLORS.skin, head, { at, scale: [0.6, 1, 0.8], outline: 0.02 });
  }

  const mask = new Mesh(
    new SphereGeometry(0.45, 48, 14, PI * 1.04, PI * 0.92, PI * 0.385, PI * 0.165),
    kit.paint(COLORS.tealDark, DoubleSide),
  );
  mask.rotation.y = PI;
  mask.scale.set(0.93, 1.08, 0.97);
  head.add(mask);
  addEye(head, -1);
  addEye(head, 1);

  kit.sphere(0.055, COLORS.skin, head, {
    at: [0, -0.06, 0.43],
    scale: [1, 0.9, 0.9],
    outline: 0.014,
  });
  const smile = new Mesh(new TorusGeometry(0.13, 0.018, 8, 24, PI * 0.75), flat(COLORS.ink));
  smile.position.set(0.02, -0.13, 0.365);
  smile.rotation.set(0.25, 0.05, PI * 1.1);
  head.add(smile);
  addHair(kit, head);
  return head;
}

function addFist(kit: ToonKit, body: Group, wrist: Vector3, direction: Vector3): void {
  const fist = new Group();
  fist.position.copy(wrist).addScaledVector(direction, 0.2);
  fist.quaternion.setFromUnitVectors(vec([0, 1, 0]), direction);
  body.add(fist);
  kit.sphere(0.215, COLORS.cream, fist, { at: [0, 0, 0], scale: [1, 1.02, 0.92] });
  for (let i = 0; i < 4; i++) {
    const at: Point = [-0.135 + i * 0.09, 0.16, 0.1];
    kit.sphere(0.07, COLORS.cream, fist, { at, scale: [0.75, 1, 1.1], outline: 0.014 });
  }
  kit.sphere(0.075, COLORS.cream, fist, {
    at: [0.13, 0, 0.18],
    scale: [1.6, 0.8, 0.9],
    outline: 0.014,
  });
}

function addArm(kit: ToonKit, body: Group, joints: [Point, Point, Point]): void {
  const [shoulder, elbow, wrist] = joints.map(vec) as [Vector3, Vector3, Vector3];
  kit.sphere(0.25, COLORS.teal, body, { at: joints[0] });
  kit.limb([shoulder, elbow], COLORS.teal, body, { radii: [0.2, 0.165], bulge: 0.03 });
  kit.limb([elbow, wrist], COLORS.teal, body, { radii: [0.17, 0.13], bulge: 0.03 });

  const direction = wrist.clone().sub(elbow).normalize();
  const cuff = elbow.clone().lerp(wrist, 0.5);
  const end = wrist.clone().addScaledVector(direction, 0.02);
  kit.limb([cuff, end], COLORS.cream, body, { radii: [0.2, 0.165] });
  addFist(kit, body, wrist, direction);
}

function addLeg(kit: ToonKit, body: Group, joints: [Point, Point, Point], toe: Point): void {
  const [hip, knee, ankle] = joints.map(vec) as [Vector3, Vector3, Vector3];
  kit.limb([hip, knee], COLORS.teal, body, { radii: [0.26, 0.19], bulge: 0.03 });
  kit.limb([knee, ankle], COLORS.teal, body, { radii: [0.19, 0.13], bulge: 0.04 });

  const top = knee.clone().lerp(ankle, 0.38);
  kit.limb([top, ankle], COLORS.cream, body, { radii: [0.225, 0.17] });
  const ring = new TorusGeometry(0.215, 0.05, 12, 30);
  const cuff = kit.shape(ring, COLORS.saffron, body, { outline: 0.02 });
  cuff.position.copy(top);
  cuff.quaternion.setFromUnitVectors(vec([0, 0, 1]), ankle.clone().sub(knee).normalize());
  kit.limb([ankle, ankle.clone().add(vec(toe))], COLORS.cream, body, { radii: [0.17, 0.13] });
}

/** The hero, flying: one fist up, the other on his hip, the cape behind. */
export function buildHero() {
  const kit = toonKit();
  const body = new Group();
  addTorso(kit, body);
  addEmblem(kit, body);
  const head = addHead(kit, body);
  addArm(kit, body, [
    [-0.68, 0.88, 0],
    [-1.12, 1.42, 0.28],
    [-1.42, 2.12, 0.72],
  ]);
  addArm(kit, body, [
    [0.68, 0.88, 0],
    [1.18, 0.42, -0.05],
    [0.74, -0.02, 0.3],
  ]);
  const left: [Point, Point, Point] = [
    [-0.23, -0.55, 0],
    [-0.36, -1.45, 0.12],
    [-0.42, -2.35, -0.2],
  ];
  const right: [Point, Point, Point] = [
    [0.23, -0.55, 0],
    [0.52, -1.15, 0.55],
    [0.5, -1.85, -0.08],
  ];
  addLeg(kit, body, left, [-0.03, -0.27, 0.12]);
  addLeg(kit, body, right, [0, -0.25, 0.06]);
  return { body, head, cape: buildCape(kit, body) };
}

import { Canvas, useFrame } from "@react-three/fiber";
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";

const NIGHT = "#0d1330";
const TOWER = "#1b2650";
const AMBER = "#ffb52e";
const CAPE = "#a02846";
const BUILDINGS = 70;
const FIELD = 46;

/** A tiny deterministic random generator: the skyline is the same on every visit. */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

function City() {
  const towers = useRef<THREE.InstancedMesh>(null);
  const lights = useRef<THREE.InstancedMesh>(null);
  const layout = useMemo(() => {
    const random = seeded(7);
    return Array.from({ length: BUILDINGS }, () => ({
      x: (random() - 0.5) * FIELD,
      z: -4 - random() * FIELD * 0.8,
      w: 1.4 + random() * 2.2,
      h: 3 + random() * 14,
    }));
  }, []);

  useLayoutEffect(() => {
    const matrix = new THREE.Matrix4();
    layout.forEach((b, i) => {
      towers.current?.setMatrixAt(
        i,
        matrix.compose(
          new THREE.Vector3(b.x, b.h / 2 - 2, b.z),
          new THREE.Quaternion(),
          new THREE.Vector3(b.w, b.h, b.w),
        ),
      );
      // One lit window per tower, at a pseudo-random height.
      lights.current?.setMatrixAt(
        i,
        matrix.compose(
          new THREE.Vector3(b.x, (b.h * ((i * 37) % 10)) / 10 - 1.5, b.z + b.w / 2 + 0.01),
          new THREE.Quaternion(),
          new THREE.Vector3(0.5, 0.35, 0.05),
        ),
      );
    });
    for (const mesh of [towers.current, lights.current]) {
      if (mesh) mesh.instanceMatrix.needsUpdate = true;
    }
  }, [layout]);

  return (
    <>
      <instancedMesh ref={towers} args={[undefined, undefined, BUILDINGS]}>
        <boxGeometry />
        <meshStandardMaterial color={TOWER} roughness={0.8} />
      </instancedMesh>
      <instancedMesh ref={lights} args={[undefined, undefined, BUILDINGS]}>
        <boxGeometry />
        <meshBasicMaterial color={AMBER} />
      </instancedMesh>
    </>
  );
}

/** The hero: built from boxes, a capsule and a sphere, so no outside model is needed. */
function Hero() {
  const group = useRef<THREE.Group>(null);
  useFrame(({ clock }) => {
    if (group.current) group.current.position.y = Math.sin(clock.elapsedTime * 1.6) * 0.04;
  });
  return (
    <group ref={group} position={[0, -2, 2]}>
      <mesh position={[0, 0.6, 0]}>
        <capsuleGeometry args={[0.28, 0.7, 6, 12]} />
        <meshStandardMaterial color="#141c3c" />
      </mesh>
      <mesh position={[0, 1.45, 0]}>
        <sphereGeometry args={[0.24, 20, 16]} />
        <meshStandardMaterial color="#141c3c" />
      </mesh>
      <mesh position={[0.06, 1.47, 0.2]}>
        <boxGeometry args={[0.3, 0.07, 0.06]} />
        <meshBasicMaterial color={AMBER} />
      </mesh>
      <mesh position={[0, 0.7, -0.3]} rotation={[0.25, 0, 0]}>
        <boxGeometry args={[0.8, 1.5, 0.04]} />
        <meshStandardMaterial color={CAPE} side={THREE.DoubleSide} />
      </mesh>
      <mesh position={[0, -0.35, 0]}>
        <boxGeometry args={[3.2, 0.3, 2]} />
        <meshStandardMaterial color={TOWER} />
      </mesh>
    </group>
  );
}

/** The camera drifts sideways and upwards as the page scrolls past each section. */
function ScrollCamera() {
  const target = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    const scrollable = document.documentElement.scrollHeight - window.innerHeight;
    const progress = scrollable > 0 ? Math.min(window.scrollY / scrollable, 1) : 0;
    target.set(-6 + progress * 12, 0.5 + progress * 5, 9 - progress * 6);
    camera.position.lerp(target, 0.06);
    camera.lookAt(0, 1 + progress * 3, -6);
  });
  return null;
}

export default function Scene3D() {
  return (
    <Canvas
      dpr={[1, 1.5]}
      camera={{ position: [-6, 0.5, 9], fov: 55 }}
      style={{ position: "absolute", inset: 0 }}
    >
      <color attach="background" args={[NIGHT]} />
      <fog attach="fog" args={[NIGHT, 12, 42]} />
      <ambientLight intensity={0.7} />
      <directionalLight position={[6, 10, 6]} intensity={1.1} color="#9fb4ff" />
      <pointLight position={[0, 1, 4]} intensity={18} color={AMBER} />
      <City />
      <Hero />
      <ScrollCamera />
    </Canvas>
  );
}

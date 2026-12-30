"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { BoardView, Lever, Screen } from "@/lib/board";
import { COLOURS, drawText, ease, useFonts, useReducedMotion } from "./three";

const CELL_X = 1.7;
const CELL_Z = 2.25;
const SCREEN_H = 1.75;
const TILT = 0.2;

type Shared = { still: boolean; fonts: boolean };

/** Rounded boxes are shared, so many levers cost little. */
const boxes = new Map<string, RoundedBoxGeometry>();
function box(x: number, y: number, z: number, radius: number) {
  const key = [x, y, z, radius].join();
  if (!boxes.has(key)) boxes.set(key, new RoundedBoxGeometry(x, y, z, 5, radius));
  return boxes.get(key)!;
}

function useText(make: () => THREE.Texture, key: string) {
  // The key says everything that changes the picture.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const texture = useMemo(() => make(), [key]);
  useEffect(() => () => texture.dispose(), [texture]);
  return texture;
}

const LAMP: Record<Lever["state"], string> = {
  idle: COLOURS.grey,
  testing: COLOURS.sun,
  clear: COLOURS.pass,
  switch: COLOURS.fail,
  unsure: COLOURS.sun,
};

function LeverPart({ lever, position, delay, active, still, fonts, onToggle }: Shared & {
  lever: Lever;
  position: [number, number, number];
  delay: number;
  active: boolean;
  onToggle: ((text: string) => void) | null;
}) {
  const pivot = useRef<THREE.Group>(null);
  const root = useRef<THREE.Group>(null);
  const cap = useRef<THREE.MeshPhysicalMaterial>(null);
  const lamp = useRef<THREE.MeshStandardMaterial>(null);
  const angle = useRef({ value: 0 });
  const rise = useRef({ value: still ? 1 : 0 });
  const wait = useRef(delay);
  const invalidate = useThree((state) => state.invalidate);
  const paint = useMemo(() => new THREE.Color(), []);
  const versions = `${lever.working ?? "none"} to ${lever.reporter ?? "none"}`;
  const label = useText(
    () =>
      drawText(512, 176, [
        { text: lever.name, size: 66, weight: 750, colour: COLOURS.ink, y: 50 },
        { text: versions, size: 50, weight: 600, colour: "#46517a", y: 126 },
      ], "center"),
    `${lever.name} ${versions} ${fonts}`,
  );

  useEffect(() => invalidate(), [lever.on, lever.state, active, label, invalidate]);

  useFrame(({ clock }, delta) => {
    if (!root.current || !pivot.current || !cap.current || !lamp.current) return;
    let moving = false;
    if (wait.current > 0 && !still) {
      wait.current -= Math.min(delta, 1 / 30);
      moving = true;
    } else {
      moving = ease(rise.current, 1, delta, 7, still);
    }
    root.current.scale.setScalar(Math.max(rise.current.value, 0.001));
    moving = ease(angle.current, lever.on ? 1 : 0, delta, 13, still) || moving;
    pivot.current.rotation.x = THREE.MathUtils.lerp(0.62, -0.62, angle.current.value);
    const guilty = lever.state === "switch";
    paint.set(lever.on ? (guilty ? COLOURS.fail : "#2f48f5") : COLOURS.ink);
    cap.current.color.lerp(paint, still ? 1 : 0.25);
    const pulse = lever.state === "testing" && !still ? 1.6 + Math.sin(clock.elapsedTime * 7) * 1.1 : 1.5;
    lamp.current.emissiveIntensity = lever.state === "idle" ? 0 : pulse;
    if (moving || lever.state === "testing" || Math.abs(cap.current.color.r - paint.r) > 0.01) invalidate();
  });

  return (
    <group position={position}>
      <group
        ref={root}
        onClick={(event) => {
          event.stopPropagation();
          onToggle?.(lever.text);
        }}
        onPointerOver={() => {
          if (onToggle) document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          document.body.style.cursor = "";
        }}
      >
        <mesh geometry={box(0.84, 0.12, 1.02, 0.05)} position={[0, 0.04, -0.18]} receiveShadow castShadow>
          <meshStandardMaterial color={active ? "#ffc94d" : "#cfd6ea"} roughness={0.35} metalness={0.25} />
        </mesh>
        <mesh geometry={box(0.24, 0.05, 0.66, 0.02)} position={[0, 0.1, -0.18]}>
          <meshStandardMaterial color="#0a1029" roughness={0.8} />
        </mesh>
        <group ref={pivot} position={[0, 0.08, -0.18]}>
          <mesh position={[0, 0.3, 0]} castShadow>
            <cylinderGeometry args={[0.07, 0.09, 0.56, 20]} />
            <meshStandardMaterial color="#dfe4f3" roughness={0.18} metalness={0.9} />
          </mesh>
          <mesh position={[0, 0.62, 0]} castShadow>
            <capsuleGeometry args={[0.17, 0.2, 10, 24]} />
            <meshPhysicalMaterial ref={cap} color={COLOURS.ink} roughness={0.25} clearcoat={1} clearcoatRoughness={0.15} />
          </mesh>
        </group>
        <mesh position={[0.6, 0.05, -0.55]}>
          <sphereGeometry args={[0.085, 20, 16]} />
          <meshStandardMaterial
            ref={lamp}
            color={LAMP[lever.state]}
            emissive={LAMP[lever.state]}
            emissiveIntensity={0}
            roughness={0.3}
          />
        </mesh>
        <mesh position={[0, 0.012, 0.6]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[1.62, 0.557]} />
          <meshBasicMaterial map={label} transparent depthWrite={false} toneMapped={false} />
        </mesh>
      </group>
    </group>
  );
}

const TONE = { pass: COLOURS.pass, fail: COLOURS.fail, plain: "#ffffff" };

function ScreenPart({ screen, width, z, still, fonts }: Shared & { screen: Screen; width: number; z: number }) {
  const group = useRef<THREE.Group>(null);
  const light = useRef<THREE.PointLight>(null);
  const jolt = useRef({ value: 0 });
  const invalidate = useThree((state) => state.invalidate);
  const pixels = Math.round((width / SCREEN_H) * 320);
  const picture = useText(
    () =>
      drawText(pixels, 320, [
        { text: screen.title, size: 150, weight: 750, colour: TONE[screen.tone], y: 128 },
        { text: screen.line, size: 50, weight: 600, colour: "#c9d3f5", y: 250 },
      ], "left", COLOURS.ink),
    `${screen.title}|${screen.line}|${screen.tone}|${pixels}|${fonts}`,
  );

  useEffect(() => {
    jolt.current.value = screen.tone === "fail" ? 1 : screen.tone === "pass" ? 0.25 : 0;
    invalidate();
  }, [picture, screen.tone, invalidate]);

  useFrame(({ clock }, delta) => {
    if (!group.current || !light.current) return;
    const moving = ease(jolt.current, 0, delta, 5, still);
    group.current.rotation.z = Math.sin(clock.elapsedTime * 55) * 0.014 * jolt.current.value;
    light.current.intensity = screen.tone === "plain" ? 0 : 5 + jolt.current.value * 16;
    if (moving) invalidate();
  });

  return (
    <group ref={group} position={[0, SCREEN_H / 2 + 0.12, z]} rotation={[-0.16, 0, 0]}>
      <mesh geometry={box(width + 0.24, SCREEN_H + 0.24, 0.3, 0.14)} position={[0, 0, -0.16]} castShadow receiveShadow>
        <meshPhysicalMaterial color={COLOURS.ceramic} roughness={0.35} clearcoat={0.6} />
      </mesh>
      <mesh position={[0, 0, 0.001]}>
        <planeGeometry args={[width, SCREEN_H]} />
        <meshBasicMaterial map={picture} toneMapped={false} />
      </mesh>
      <pointLight ref={light} color={TONE[screen.tone]} position={[0, -0.3, 1.1]} distance={7} decay={1.6} intensity={0} />
    </group>
  );
}

/** Moves the camera so that the console just fills the canvas, whatever their shapes. */
function frame(camera: THREE.PerspectiveCamera, width: number, depth: number) {
  const slope = 0.86;
  const lean = new THREE.Euler(TILT, 0, 0);
  const corners = [-1, 1].flatMap((side) =>
    [
      [-0.5, depth / 2],
      [0.6, depth / 2],
      [SCREEN_H + 0.35, -depth / 2 - 0.55],
    ].map(([y, z]) => new THREE.Vector3((side * (width + 0.3)) / 2, y, z).applyEuler(lean)),
  );
  const target = new THREE.Vector3();
  let distance = 20;
  camera.clearViewOffset();
  for (let round = 0; round < 12; round++) {
    camera.position.set(0, target.y + Math.sin(slope) * distance, target.z + Math.cos(slope) * distance);
    camera.lookAt(target);
    camera.updateMatrixWorld();
    const seen = corners.map((corner) => corner.clone().project(camera));
    const high = Math.max(...seen.map((point) => point.y));
    const low = Math.min(...seen.map((point) => point.y));
    const wide = Math.max(...seen.map((point) => Math.abs(point.x)));
    target.y += ((high + low) / 2) * distance * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    distance *= Math.max((high - low) / 2, wide) / 0.96;
  }
}

/** Keeps the whole console in view for any canvas shape, and leans it towards the pointer. */
function Rig({ width, depth, still, children }: { width: number; depth: number; still: boolean; children: React.ReactNode }) {
  const group = useRef<THREE.Group>(null);
  const lean = useRef({ x: { value: 0 }, y: { value: 0 } });
  const goal = useRef({ x: 0, y: 0 });
  const framed = useRef("");
  const gl = useThree((state) => state.gl);
  const invalidate = useThree((state) => state.invalidate);

  useEffect(() => {
    if (still) return;
    const area = gl.domElement;
    const move = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      const frame = area.getBoundingClientRect();
      goal.current = {
        x: ((event.clientX - frame.left) / frame.width - 0.5) * 0.22,
        y: ((event.clientY - frame.top) / frame.height - 0.5) * 0.1,
      };
      invalidate();
    };
    const leave = () => {
      goal.current = { x: 0, y: 0 };
      invalidate();
    };
    area.addEventListener("pointermove", move);
    area.addEventListener("pointerleave", leave);
    return () => {
      area.removeEventListener("pointermove", move);
      area.removeEventListener("pointerleave", leave);
    };
  }, [gl, invalidate, still]);

  useFrame(({ camera, size }, delta) => {
    if (!(camera instanceof THREE.PerspectiveCamera) || !group.current) return;
    const shape = `${width} ${depth} ${size.width} ${size.height}`;
    if (framed.current !== shape) {
      framed.current = shape;
      frame(camera, width, depth);
    }
    const a = ease(lean.current.x, goal.current.x, delta, 6, still);
    const b = ease(lean.current.y, goal.current.y, delta, 6, still);
    group.current.rotation.set(TILT + lean.current.y.value, lean.current.x.value, 0);
    if (a || b) invalidate();
  });
  return <group ref={group}>{children}</group>;
}

function columnsFor(count: number, narrow: boolean) {
  if (narrow) return count <= 15 ? 3 : 4;
  if (count <= 5) return Math.max(count, 3);
  if (count <= 12) return Math.ceil(count / 2) > 5 ? 6 : 5;
  return Math.min(8, Math.ceil(count / 3));
}

export default function Console3D({ view, narrow, active, onToggle }: {
  view: BoardView;
  narrow: boolean;
  active: string | null;
  onToggle: ((text: string) => void) | null;
}) {
  const still = useReducedMotion();
  const fonts = useFonts();
  const { levers, screen } = view;
  const columns = columnsFor(levers.length, narrow);
  const rows = Math.max(1, Math.ceil(levers.length / columns));
  const width = columns * CELL_X + 0.5;
  const depth = rows * CELL_Z + 0.5;
  const shared = { still, fonts };

  return (
    <Canvas
      aria-hidden="true"
      frameloop="demand"
      flat
      shadows="percentage"
      dpr={[1, 2]}
      camera={{ fov: 26, near: 1, far: 90, position: [0, 9, 10] }}
      gl={{ alpha: true, antialias: true }}
      style={{ touchAction: "pan-y" }}
      onCreated={({ gl }) => gl.domElement.setAttribute("tabindex", "-1")}
    >
      <hemisphereLight args={["#ffffff", "#8c9bff", 1.75]} />
      <directionalLight
        position={[-5, 9, 5]}
        intensity={1.75}
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-camera-left={-9}
        shadow-camera-right={9}
        shadow-camera-top={9}
        shadow-camera-bottom={-9}
        shadow-radius={6}
      />
      <Rig width={width} depth={depth} still={still}>
        <mesh geometry={box(width, 0.5, depth, 0.2)} position={[0, -0.25, 0]} receiveShadow castShadow>
          <meshPhysicalMaterial color={COLOURS.ceramic} roughness={0.4} clearcoat={0.5} clearcoatRoughness={0.3} />
        </mesh>
        <ScreenPart screen={screen} width={width - 0.5} z={-depth / 2 + 0.02} {...shared} />
        {levers.map((lever, index) => {
          const row = Math.floor(index / columns);
          const inRow = Math.min(columns, levers.length - row * columns);
          const x = ((index % columns) - (inRow - 1) / 2) * CELL_X;
          return (
            <LeverPart
              key={lever.text}
              lever={lever}
              position={[x, 0, (row - (rows - 1) / 2) * CELL_Z + 0.06]}
              delay={0.15 + index * 0.05}
              active={active === lever.text}
              onToggle={onToggle}
              {...shared}
            />
          );
        })}
      </Rig>
    </Canvas>
  );
}

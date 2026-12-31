"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import land from "@/lib/land.json";
import { COLOURS, ease, useReducedMotion } from "./three";

export type Meridian = { minutes: number; outcome: string; starts: boolean };

export type Pin = { lon: number; lat: number; outcome: string };

const PIN: Record<string, string> = { PASS: COLOURS.pass, FAIL: COLOURS.fail, untested: "#ffffff" };

function pinPlace({ lon, lat }: Pin): [number, number, number] {
  const a = THREE.MathUtils.degToRad(lon);
  const b = THREE.MathUtils.degToRad(lat);
  return [Math.cos(b) * Math.sin(a) * 1.02, Math.sin(b) * 1.02, Math.cos(b) * Math.cos(a) * 1.02];
}

/** The sun moves 15 degrees an hour, so one minute of offset is a quarter of a degree. */
const longitude = (minutes: number) => THREE.MathUtils.degToRad(minutes / 4);

function Land() {
  const dots = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const place = new THREE.Object3D();
    land.forEach(([lon, lat], index) => {
      const a = THREE.MathUtils.degToRad(lon);
      const b = THREE.MathUtils.degToRad(lat);
      place.position.set(Math.cos(b) * Math.sin(a), Math.sin(b), Math.cos(b) * Math.cos(a)).multiplyScalar(1.002);
      place.lookAt(place.position.clone().multiplyScalar(2));
      place.updateMatrix();
      dots.current?.setMatrixAt(index, place.matrix);
    });
    if (dots.current) dots.current.instanceMatrix.needsUpdate = true;
  }, []);
  return (
    <instancedMesh ref={dots} args={[undefined, undefined, land.length]}>
      <circleGeometry args={[0.0165, 8]} />
      <meshBasicMaterial color="#aebcff" />
    </instancedMesh>
  );
}

type Props = { meridians: Meridian[]; pins?: Pin[]; facing: number };

function World({ meridians, pins = [], facing }: Props) {
  const still = useReducedMotion();
  const spin = useRef<THREE.Group>(null);
  const turn = useRef({ value: -longitude(facing) - (still ? 0 : 2.4) });
  const goal = useRef(-longitude(facing));
  const gl = useThree((state) => state.gl);
  const invalidate = useThree((state) => state.invalidate);
  const arc = useMemo(() => new THREE.TorusGeometry(1.012, 0.009, 8, 72, Math.PI), []);
  const thick = useMemo(() => new THREE.TorusGeometry(1.014, 0.022, 10, 72, Math.PI), []);
  useEffect(() => () => [arc, thick].forEach((shape) => shape.dispose()), [arc, thick]);

  useEffect(() => {
    goal.current = -longitude(facing);
    invalidate();
  }, [facing, invalidate]);

  useEffect(() => invalidate(), [pins, invalidate]);

  useEffect(() => {
    const area = gl.domElement;
    let last: number | null = null;
    const down = (event: PointerEvent) => {
      last = event.clientX;
      area.setPointerCapture(event.pointerId);
    };
    const move = (event: PointerEvent) => {
      if (last === null) return;
      goal.current += (event.clientX - last) * 0.008;
      last = event.clientX;
      invalidate();
    };
    const up = () => {
      last = null;
    };
    area.addEventListener("pointerdown", down);
    area.addEventListener("pointermove", move);
    area.addEventListener("pointerup", up);
    area.addEventListener("pointercancel", up);
    return () => {
      area.removeEventListener("pointerdown", down);
      area.removeEventListener("pointermove", move);
      area.removeEventListener("pointerup", up);
      area.removeEventListener("pointercancel", up);
    };
  }, [gl, invalidate]);

  useFrame((_, delta) => {
    if (!spin.current) return;
    if (ease(turn.current, goal.current, delta, 3.2, still)) invalidate();
    spin.current.rotation.y = turn.current.value;
  });

  return (
    <group rotation={[0.3, 0, 0]}>
      <group ref={spin}>
        <mesh>
          <sphereGeometry args={[1, 64, 48]} />
          <meshStandardMaterial color="#1c2f9e" roughness={0.6} metalness={0.1} />
        </mesh>
        <Land />
        {meridians.map((item) => (
          <group key={item.minutes} rotation={[0, longitude(item.minutes) - Math.PI / 2, 0]}>
            <mesh geometry={item.starts ? thick : arc} rotation={[0, 0, -Math.PI / 2]}>
              <meshBasicMaterial
                color={item.outcome === "PASS" ? COLOURS.pass : item.outcome === "FAIL" ? COLOURS.fail : COLOURS.sun}
                toneMapped={false}
              />
            </mesh>
          </group>
        ))}
        {pins.map((pin) => (
          <mesh key={`${pin.lon} ${pin.lat}`} position={pinPlace(pin)}>
            <sphereGeometry args={[pin.outcome === "untested" ? 0.026 : 0.055, 20, 16]} />
            <meshBasicMaterial color={PIN[pin.outcome] ?? COLOURS.sun} toneMapped={false} />
          </mesh>
        ))}
      </group>
    </group>
  );
}

export default function Globe3D(props: Props) {
  return (
    <Canvas
      aria-hidden="true"
      frameloop="demand"
      dpr={[1, 2]}
      camera={{ fov: 30, position: [0, 0, 4.0] }}
      style={{ touchAction: "pan-y", cursor: "grab" }}
    >
      <ambientLight intensity={1.5} />
      <directionalLight position={[-3, 3, 4]} intensity={2.4} />
      <World {...props} />
    </Canvas>
  );
}

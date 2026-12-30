"use client";

import { useSyncExternalStore } from "react";
import * as THREE from "three";

export const COLOURS = {
  ceramic: "#f3f5fb",
  ink: "#10183a",
  pass: "#46dba0",
  fail: "#ff6a52",
  sun: "#ffc94d",
  grey: "#a7b0cb",
};

const MOTION = "(prefers-reduced-motion: reduce)";

export function useReducedMotion(): boolean {
  return useSyncExternalStore(
    (changed) => {
      const query = matchMedia(MOTION);
      query.addEventListener("change", changed);
      return () => query.removeEventListener("change", changed);
    },
    () => matchMedia(MOTION).matches,
    () => false,
  );
}

let webgl: boolean | null = null;
function hasWebGL() {
  if (webgl === null) {
    const context = document.createElement("canvas").getContext("webgl2");
    webgl = context !== null;
    context?.getExtension("WEBGL_lose_context")?.loseContext();
  }
  return webgl;
}
/** Without WebGL the page shows the same switches as plain buttons. */
export const useWebGL = () => useSyncExternalStore(() => () => {}, hasWebGL, () => false);

let fonts = false;
/** Text drawn on the 3D parts needs the page's font to be loaded first. */
export const useFonts = () =>
  useSyncExternalStore(
    (changed) => {
      const load = [600, 750].map((weight) => document.fonts.load(`${weight} 40px "Hanken Grotesk Variable"`));
      Promise.allSettled(load).then(() => {
        fonts = true;
        changed();
      });
      return () => {};
    },
    () => fonts,
    () => false,
  );

/** Move a value towards its target. Returns true while it still moves. */
export function ease(object: { value: number }, target: number, delta: number, speed: number, instant: boolean) {
  const left = target - object.value;
  if (instant || Math.abs(left) < 0.0015) {
    object.value = target;
    return false;
  }
  object.value += left * (1 - Math.exp(-speed * Math.min(delta, 1 / 30)));
  return true;
}

type Line = { text: string; size: number; weight: number; colour: string; y: number };

export function drawText(width: number, height: number, lines: Line[], align: "center" | "left", ground?: string) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const pen = canvas.getContext("2d")!;
  if (ground) {
    pen.fillStyle = ground;
    pen.fillRect(0, 0, width, height);
  }
  pen.textAlign = align;
  pen.textBaseline = "middle";
  const edge = align === "left" ? 48 : 8;
  for (const line of lines) {
    let { size } = line;
    let { text } = line;
    const face = () => {
      pen.font = `${line.weight} ${size}px "Hanken Grotesk Variable", sans-serif`;
    };
    face();
    while (pen.measureText(text).width > width - edge * 2 && size > line.size * 0.62) {
      size -= 2;
      face();
    }
    while (pen.measureText(text).width > width - edge * 2 && text.length > 4) text = `${text.slice(0, -2).trimEnd()}…`;
    pen.fillStyle = line.colour;
    pen.fillText(text, align === "left" ? edge : width / 2, line.y);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

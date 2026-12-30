"use client";

import { useState } from "react";
import type { Runs } from "@/lib/api";

/** Text and colour both carry the outcome. */
export function Outcome({ value, runs }: { value: string; runs?: number }) {
  const kind = value === "PASS" ? "pass" : value === "FAIL" ? "fail" : "other";
  return (
    <span className={`outcome ${kind}`}>
      {value}
      {runs ? <span className="runs">{runs} of 3</span> : null}
    </span>
  );
}

/** A drawing of a switch. The text beside it always says the same thing. */
export function Switch({ on }: { on: boolean }) {
  return <span className={on ? "switch on" : "switch"} aria-hidden="true" />;
}

export function ProofRow({ base, on, change, result }: { base: string; on: boolean; change: string; result: Runs }) {
  return (
    <li className="proof-row">
      <Switch on={on} />
      <span className="proof-text">
        {base}
        <strong>{change}</strong>
      </span>
      <Outcome value={result.outcome} runs={result.runs} />
    </li>
  );
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState("Copy");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("Copied");
    } catch {
      setState("Select the text to copy it");
    }
    setTimeout(() => setState("Copy"), 2000);
  }
  return (
    <button type="button" className="quiet" onClick={copy} aria-label={`${state}: ${label}`}>
      {state}
    </button>
  );
}

export function Section({ number, title, children }: { number: number; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`part-${number}`} className="part">
      <h2 id={`part-${number}`} tabIndex={-1}>
        <span className="number">{number}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { CaseView, Job, RecordView } from "@/lib/api";
import { causesOf, idleBoard, liveBoard, proofSteps, recorded, resultBoard, runningBoard, type BoardView } from "@/lib/board";
import Cities, { type Live } from "./Cities";
import { Switch } from "./Parts";
import { useReducedMotion, useWebGL } from "./three";

const Console3D = dynamic(() => import("./Console3D"), { ssr: false });

const NARROW = "(max-width: 640px)";
const STEP_MS = 1700;

function useNarrow() {
  return useSyncExternalStore(
    (changed) => {
      const query = matchMedia(NARROW);
      query.addEventListener("change", changed);
      return () => query.removeEventListener("change", changed);
    },
    () => matchMedia(NARROW).matches,
    () => false,
  );
}

/** The 3D console, with the same switches as buttons for keyboards, screen readers and no WebGL. */
function Console({ view, onToggle }: { view: BoardView; onToggle: ((text: string) => void) | null }) {
  const webgl = useWebGL();
  const narrow = useNarrow();
  const [active, setActive] = useState<string | null>(null);
  return (
    <div className={`console${webgl ? "" : " flat"}${view.levers.length <= 3 ? " short" : ""}`}>
      {webgl ? (
        <Console3D view={view} narrow={narrow} active={active} onToggle={onToggle} />
      ) : (
        <p className={`flat-screen ${view.screen.tone}`}>
          <strong>{view.screen.title}</strong> {view.screen.line}
        </p>
      )}
      <ul className="levers" aria-label="Differences between the two setups">
        {view.levers.map((lever) => (
          <li key={lever.text}>
            <button
              type="button"
              aria-pressed={lever.on}
              disabled={!onToggle}
              onClick={() => onToggle?.(lever.text)}
              onFocus={() => setActive(lever.text)}
              onBlur={() => setActive(null)}
            >
              <Switch on={lever.on} /> {lever.name} {lever.working ?? "none"} to {lever.reporter ?? "none"}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function IdleStage({ view, guess, onGuess }: {
  view: CaseView | undefined;
  guess: string | null;
  onGuess: (text: string | null) => void;
}) {
  const board = idleBoard(view, guess);
  if (!view) {
    board.screen = { title: "Your bug", line: "Its switches appear here when you investigate", tone: "plain" };
  }
  return (
    <section className="stage" aria-labelledby="stage-title">
      <h2 id="stage-title">Every environment bug has a switch.</h2>
      <p>
        {view
          ? "Each lever is one difference between a setup that works and the reporter's. Pull the one you suspect, then investigate."
          : "Fill in the form. FlipPoint compares the reporter's setup with yours and tests what differs."}
      </p>
      <Console view={board} onToggle={(text) => onGuess(text === guess ? null : text)} />
    </section>
  );
}

export function RunStage({ job }: { job: Job }) {
  const waiting = job.state === "waiting";
  const board = useMemo(() => runningBoard(job.case?.switches ?? [], job.messages), [job]);
  const log = useRef<HTMLOListElement>(null);
  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [job.messages.length]);
  return (
    <section className="stage progress" aria-labelledby="stage-title">
      <h2 id="stage-title">{waiting ? "Waiting for another investigation to finish" : "Investigating"}</h2>
      <p>Every lever that moves is a real test in a locked-down container. New containers can take a minute to build.</p>
      <Console view={board} onToggle={null} />
      <ol ref={log} tabIndex={0} role="log" aria-label="Progress">
        {job.messages.map((text, index) => (
          <li key={index}>{text}</li>
        ))}
      </ol>
    </section>
  );
}

const outcomeText = (record: RecordView, on: ReadonlySet<string>) => {
  const runs = recorded(record, on);
  return runs ? `${runs.outcome}, ${runs.runs} of ${runs.runs} ${runs.runs === 1 ? "run" : "runs"}` : "not tested";
};

function Guess({ record, guess }: { record: RecordView; guess: string }) {
  if (!record.found || !record.flips) return null;
  const right = causesOf(record.flips).includes(guess);
  const status = record.flips.tested.find((flip) => flip.text === guess)?.status;
  const name = record.case.switches.find((item) => item.text === guess)?.name;
  if (!name) return null;
  return (
    <p className="guess">
      You guessed {name}.{" "}
      {right
        ? "The tests agree with you."
        : status === "no effect"
          ? "The tests say it has no effect."
          : "The tests point somewhere else."}
    </p>
  );
}

export function ResultStage({ record, guess }: { record: RecordView; guess: string | null }) {
  const still = useReducedMotion();
  const steps = useMemo(() => proofSteps(record), [record]);
  const [on, setOn] = useState<ReadonlySet<string>>(() => new Set());
  // The number of the step being shown while the proof plays, or null.
  const [playing, setPlaying] = useState<number | null>(record.found ? 0 : null);
  const [live, setLive] = useState<Live | null>(null);
  const showLive = (next: Live | null) => {
    setPlaying(null);
    setLive(next);
  };

  useEffect(() => {
    if (playing === null) return;
    const timer = setTimeout(
      () => {
        const next = playing + 1;
        if (next >= steps.length) {
          setPlaying(null);
          return;
        }
        setOn(new Set(steps[next].on));
        setPlaying(next);
      },
      playing === 0 ? STEP_MS + 500 : STEP_MS,
    );
    return () => clearTimeout(timer);
  }, [playing, steps]);

  const show = (texts: Iterable<string>) => {
    setPlaying(null);
    setLive(null);
    setOn(new Set(texts));
  };
  const toggle = (text: string) => {
    const next = new Set(on);
    if (!next.delete(text)) next.add(text);
    show(next);
  };
  const current = steps.findIndex((step) => step.on.length === on.size && step.on.every((text) => on.has(text)));

  return (
    <section className="stage result" aria-labelledby="stage-title">
      <p className="about">
        Investigation {record.id}: {record.case.issue.split("\n")[0]}
      </p>
      <h2 id="stage-title">{record.verdict}</h2>
      {record.found && record.flips && <p className="cause">{record.flips.cause}</p>}
      {guess && <Guess record={record} guess={guess} />}
      <Console
        view={live ? liveBoard(record, live.city, live.run) : resultBoard(record, on)}
        onToggle={record.flips ? toggle : null} />
      {record.flips && (
        <>
          <p className="caption" aria-live={playing === null ? "polite" : "off"}>
            {live ? (
              <>
                Reporter&apos;s setup, in {live.city.name}: <strong>{live.run ? live.run.outcome : "running now"}</strong>
              </>
            ) : (
              <>
                {current >= 0 ? steps[current].name : `${on.size} of ${record.case.switches.length} switches on`}:{" "}
                <strong>{outcomeText(record, on)}</strong>
              </>
            )}
          </p>
          <div className="steps">
            {steps.map((step, index) => (
              <button key={step.name} type="button" aria-pressed={!live && index === current} onClick={() => show(step.on)}>
                {step.name}
              </button>
            ))}
            {record.found && !still && (
              <button
                type="button"
                className="replay"
                onClick={() => {
                  setLive(null);
                  setOn(new Set());
                  setPlaying(0);
                }}
              >
                Replay the proof
              </button>
            )}
          </div>
          <p className="aside-note">
            Pull any lever yourself. Levers show saved results only, so a combination that was never run says so.
          </p>
          {record.cities.length > 0 && <Cities record={record} live={live} onLive={showLive} />}
        </>
      )}
      <a href="#part-4">Go to the proof card</a>
    </section>
  );
}

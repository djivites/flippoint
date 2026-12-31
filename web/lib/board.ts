import type { CaseView, City, CityRun, Flips, RecordView, Runs, SwitchInfo } from "./api";

export type LeverState = "idle" | "testing" | "clear" | "switch" | "unsure";
export type Lever = SwitchInfo & { on: boolean; state: LeverState };
export type Screen = { title: string; line: string; tone: "pass" | "fail" | "plain" };
export type BoardView = { levers: Lever[]; screen: Screen };

const STATES: Record<string, LeverState> = {
  switch: "switch",
  "no effect": "clear",
  partial: "unsure",
  "could not test": "unsure",
};

const lever = (info: SwitchInfo, on: boolean, state: LeverState): Lever => ({ ...info, on, state });

/** Before a run: the levers only show what differs. A raised lever is the visitor's guess. */
export function idleBoard(view: CaseView | undefined, guess: string | null): BoardView {
  const switches = view?.switches ?? [];
  const picked = switches.find((item) => item.text === guess);
  return {
    levers: switches.map((item) => lever(item, item.text === guess, "idle")),
    screen: picked
      ? { title: `${picked.name}?`, line: "Your guess. Investigate to test it", tone: "plain" }
      : { title: "Which one?", line: `${switches.length} differences between the two setups`, tone: "plain" },
  };
}

/** During a run: rebuilt from the messages, whose wording tests/test_api.py keeps fixed. */
export function runningBoard(switches: SwitchInfo[], messages: string[]): BoardView {
  const levers = new Map(switches.map((item) => [item.text, lever(item, false, "idle")]));
  const raise = (wanted: (item: Lever) => boolean) =>
    levers.forEach((item) => {
      item.on = wanted(item);
    });
  let screen: Screen = { title: "Starting", line: "", tone: "plain" };

  for (const text of messages) {
    screen = { title: "Working", line: text, tone: "plain" };
    const group = /^(Added|Removed) (.+): (not )?(FAIL|PASS)$/.exec(text);
    if (text.startsWith("Testing ")) {
      const item = levers.get(text.slice(8));
      if (item) {
        raise((other) => other === item);
        item.state = "testing";
        screen = { title: item.name, line: "On the working setup, does it cause the bug?", tone: "plain" };
      }
    } else if (group) {
      const names = group[2].split(", ");
      raise((item) => names.includes(item.name) === (group[1] === "Added"));
      const failed = (group[4] === "FAIL") !== Boolean(group[3]);
      screen = { title: failed ? "FAIL" : "PASS", line: text, tone: failed ? "fail" : "pass" };
    } else if (text.startsWith("Pair proven: ")) {
      const names = text.slice(13).split(" and ");
      levers.forEach((item) => {
        if (names.includes(item.name)) item.state = "switch";
      });
      raise((item) => names.includes(item.name));
      screen = { title: "Pair proven", line: names.join(" and "), tone: "fail" };
    } else {
      const item = [...levers.values()].find((other) => text.startsWith(`${other.text}: `));
      const status = item && text.slice(item.text.length + 2);
      if (item && status && STATES[status]) {
        item.state = STATES[status];
        item.on = item.state === "switch";
        screen =
          item.state === "switch"
            ? { title: "Switch found", line: item.text, tone: "fail" }
            : { title: "Not this one", line: `${item.name}: ${status}`, tone: "plain" };
      } else if (/^UTC[+-]\d/.test(text)) {
        const [offset, outcome] = text.split(": ");
        screen = { title: offset, line: outcome, tone: outcome === "PASS" ? "pass" : outcome === "FAIL" ? "fail" : "plain" };
      } else if (text.startsWith("Reading")) screen.title = "Reading";
      else if (text.startsWith("Test ") || text.startsWith("Putting")) screen.title = "Proof gate";
      else if (text.startsWith("Ranking")) screen.title = "Ranking";
      else if (text.startsWith("Running")) screen.title = "Both setups";
      else if (text.startsWith("No single")) screen.title = "Groups";
    }
  }
  return { levers: [...levers.values()], screen };
}

export const causesOf = (flips: Flips): string[] =>
  flips.pair
    ? [flips.pair.first, flips.pair.second]
    : flips.tested.filter((flip) => flip.status === "switch").map((flip) => flip.text);

/**
 * The saved runs for exactly this combination of switches, or null if FlipPoint never ran it.
 * Nothing is worked out from other combinations.
 */
export function recorded(record: RecordView, on: ReadonlySet<string>): Runs | null {
  const { flips, case: view } = record;
  if (!flips) return null;
  const causes = causesOf(flips);
  const all = view.switches.length;
  const off = view.switches.filter((item) => !on.has(item.text)).map((item) => item.text);
  const same = (items: string[]) => items.length === causes.length && items.every((item) => causes.includes(item));

  if (on.size === 0) return flips.working;
  if (off.length === 0) return flips.reporter;
  if (flips.pair) {
    if ([...on].every((item) => causes.includes(item))) {
      const { first, second, table } = flips.pair;
      const row = table.find((line) => line.first_on === on.has(first) && line.second_on === on.has(second));
      if (row) return row;
    }
    if (same(off)) return flips.pair.removed;
  }
  if (on.size === 1) {
    const flip = flips.tested.find((item) => on.has(item.text));
    if (flip?.added) return flip.added;
    if (flip?.status === "no effect") return { outcome: "PASS", runs: 1 };
  }
  if (off.length === 1 && all > 1) {
    return flips.tested.find((item) => item.text === off[0])?.removed ?? null;
  }
  return null;
}

export type Step = { name: string; on: string[] };

/** The reporter's setup in another city, tested just now. `run` is null while the test runs. */
export function liveBoard(record: RecordView, city: City, run: CityRun | null): BoardView {
  const everything = new Set(record.case.switches.map((item) => item.text));
  const board = resultBoard(record, everything);
  return {
    levers: board.levers.map((item) =>
      item.kind === "timezone"
        ? {
            ...item,
            reporter: city.tz,
            on: city.tz !== item.working,
            state: !run ? "testing" : run.outcome === "FAIL" ? "switch" : run.outcome === "PASS" ? "clear" : "unsure",
          }
        : item,
    ),
    screen: run
      ? {
          title: run.outcome,
          line: `${city.name}${run.offset && `, ${run.offset}`}. ${run.runs} live runs`,
          tone: run.outcome === "PASS" ? "pass" : run.outcome === "FAIL" ? "fail" : "plain",
        }
      : { title: city.name, line: "Running the test there now", tone: "plain" },
  };
}

/** The proof, one position of the switches at a time. */
export function proofSteps(record: RecordView): Step[] {
  const all = record.case.switches.map((item) => item.text);
  const causes = record.flips ? causesOf(record.flips) : [];
  const names = record.case.switches.filter((item) => causes.includes(item.text)).map((item) => item.name);
  const steps: Step[] = [{ name: "Working setup", on: [] }];
  if (causes.length === 2) {
    steps.push(...causes.map((cause, index) => ({ name: `Plus ${names[index] ?? "one"} only`, on: [cause] })));
  }
  if (causes.length > 0) steps.push({ name: `Working, plus ${names.join(" and ")}`, on: causes });
  steps.push({ name: "Reporter's setup", on: all });
  if (causes.length > 0) {
    steps.push({ name: `Reporter's, without ${names.join(" and ")}`, on: all.filter((text) => !causes.includes(text)) });
  }
  // With few differences two steps can be the same position, such as a case with a single difference.
  return steps.filter(
    (step, index) => steps.findIndex((other) => [...other.on].sort().join() === [...step.on].sort().join()) === index,
  );
}

export function resultBoard(record: RecordView, on: ReadonlySet<string>): BoardView {
  const { flips } = record;
  const causes = flips ? causesOf(flips) : [];
  const runs = recorded(record, on);
  const { expected, actual } = record.case;
  const short = (text: string) => text.length > 0 && text.length <= 14 && !text.includes("\n");
  const shown =
    runs && short(expected) && short(actual)
      ? runs.outcome === "PASS"
        ? `Expected ${expected}. `
        : runs.outcome === "FAIL"
          ? `Reported ${actual}, not ${expected}. `
          : ""
      : "";
  return {
    levers: record.case.switches.map((item) => {
      const flip = flips?.tested.find((other) => other.text === item.text);
      return lever(item, on.has(item.text), causes.includes(item.text) ? "switch" : flip ? STATES[flip.status] : "idle");
    }),
    screen: !flips
      ? { title: "No test", line: "No test was accepted, so nothing was run", tone: "plain" }
      : runs
        ? {
            title: runs.outcome,
            line: `${shown}${runs.runs} ${runs.runs === 1 ? "run" : "runs"}`,
            tone: runs.outcome === "PASS" ? "pass" : runs.outcome === "FAIL" ? "fail" : "plain",
          }
        : { title: "Not tested", line: "FlipPoint never ran this combination", tone: "plain" },
  };
}

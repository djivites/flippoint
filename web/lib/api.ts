export type Setup = { python: string; packages: Record<string, string>; tz: string };

export type SwitchInfo = {
  text: string;
  kind: "python" | "package" | "timezone";
  name: string;
  working: string | null;
  reporter: string | null;
};

export type CaseView = {
  issue: string;
  link: string;
  note: string;
  /** The error the reporter saw, or empty if the app gave a wrong value instead. */
  crash: string;
  expected: string;
  actual: string;
  command: string;
  skipped: string[];
  working: Setup;
  reporter: Setup;
  switches: SwitchInfo[];
};

export type Demo = CaseView & { id: string; name: string };

export type Runs = { outcome: "PASS" | "FAIL" | "ERROR" | "FLAKY"; runs: number };

export type Pair = {
  kind: "together" | "either";
  first: string;
  second: string;
  table: (Runs & { first_on: boolean; second_on: boolean })[];
  removed: Runs;
};

export type Flips = {
  working: Runs;
  reporter: Runs;
  failure: string;
  tested: {
    text: string;
    status: "switch" | "partial" | "no effect" | "could not test";
    note: string;
    added: Runs | null;
    removed: Runs | null;
  }[];
  untested: string[];
  cause: string;
  pair: Pair | null;
  pair_note: string;
};

export type City = { name: string; tz: string; lon: number; lat: number };

export type CityRun = {
  city: string;
  tz: string;
  offset: string;
  outcome: string;
  runs: number;
  seconds: number;
  message: string;
};

export type RecordView = {
  id: number;
  created: string;
  case: CaseView;
  verdict: string;
  meaning: string;
  found: boolean;
  needs_human_check: boolean;
  approved: boolean;
  can_approve: boolean;
  missing: string[];
  symptom: string | null;
  notes: string[];
  attempts: { number: number; code: string; accepted: boolean; reason: string; source_quote: string }[];
  test: string;
  suspects: { text: string; reason: string; link: string | null }[];
  /** For a proven package: its place in the test order, with and without the search. */
  search_order: { name: string; place: number; without_search: number; of: number } | null;
  flips: Flips | null;
  flip_point: {
    label: string | null;
    passes: string | null;
    note: string;
    places: string[];
    offsets: { label: string; minutes: number; outcome: string; starts: boolean }[];
  } | null;
  workaround: { setting: string; works: boolean; changes_time: boolean } | null;
  location: { file: string; line: number; text: string; reason: string } | null;
  rerun: string | null;
  /** Empty when the timezone is not the switch. */
  cities: City[];
};

/** What a GitHub link gave: the issue's code, both setups, and what the code printed in each. */
export type Draft = {
  title: string;
  name: string;
  code: string;
  facts: { label: string; value: string; source: string }[];
  reporter_date: string;
  working_date: string;
  reporter_printed: string;
  working_printed: string;
  seen_in_issue: boolean;
};

export type Job = {
  link: string;
  draft: Draft | null;
  id: string;
  state: "waiting" | "running" | "done" | "failed";
  messages: string[];
  record: number | null;
  error: string;
  case: CaseView | null;
};

export type Summary = { id: number; created: string; issue: string; verdict: string };

export type Row = {
  id: number;
  issue: string;
  verdict: string;
  cause: string;
  next: string;
  /** Only evaluation cases have a known answer. */
  correct: boolean | null;
};

export type OwnBug = {
  issue: string;
  report: unknown;
  project: string;
  python: string;
  tz: string;
  packages: string;
};

/** Every failure becomes an Error whose message can be shown as it is. */
async function call<T>(path: string, body?: unknown): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api/${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json", "X-FlipPoint": "1" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new Error("The FlipPoint server is not answering. Start it with: python api.py");
  }
  const data = await reply.json().catch(() => null);
  if (!reply.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : `The server answered with error ${reply.status}.`);
  }
  return data as T;
}

export const api = {
  demos: () => call<Demo[]>("demos"),
  recent: () => call<Summary[]>("investigations"),
  list: () => call<Row[]>("list"),
  record: (id: string) => call<RecordView>(`investigations/${encodeURIComponent(id)}`),
  job: (id: string) => call<Job>(`jobs/${encodeURIComponent(id)}`),
  start: (body: { demo: string } | { own: OwnBug } | { read: string }) => call<Job>("investigations", body),
  approve: (id: number) => call<Job>(`investigations/${id}/approve`, {}),
  editTest: (id: number, code: string) => call<Job>(`investigations/${id}/test`, { code }),
  city: (id: number, city: string) => call<CityRun>(`investigations/${id}/city`, { city }),
  readIssue: (link: string) => call<Job>("read-issue", { link }),
  issue: (link: string) => call<{ text: string }>("issue", { link }),
};

export const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

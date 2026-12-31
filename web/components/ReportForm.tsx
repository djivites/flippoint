"use client";

import { useState } from "react";
import { api, message, type CaseView, type Demo, type OwnBug, type Setup } from "@/lib/api";

const OWN = "own";

function SetupText({ title, setup }: { title: string; setup: Setup }) {
  const lines = [`Python ${setup.python}`, `TZ=${setup.tz}`];
  for (const [name, version] of Object.entries(setup.packages)) lines.push(`${name}==${version}`);
  return (
    <div>
      <h4>{title}</h4>
      <pre>{lines.join("\n")}</pre>
    </div>
  );
}

export function CaseSummary({ view }: { view: CaseView }) {
  return (
    <div className="case">
      <p className="issue">{view.issue}</p>
      {view.link && (
        <p className="hint">
          From{" "}
          <a href={view.link} target="_blank" rel="noreferrer">
            {view.link.replace("https://github.com/", "").replace("/issues/", " issue ")}
          </a>
          . {view.note}
        </p>
      )}
      <dl className={view.crash && !view.actual ? "facts wide" : "facts"}>
        <div>
          <dt>Expected</dt>
          <dd>{view.expected || "not given"}</dd>
        </div>
        <div>
          <dt>Got</dt>
          <dd>{view.actual || view.crash || "not given"}</dd>
        </div>
      </dl>
      <p className="command">
        <code>{view.command || "no command given"}</code>
      </p>
      <details>
        <summary>Compare both setups</summary>
        <div className="setups">
          <SetupText title="Works" setup={view.working} />
          <SetupText title="Reporter" setup={view.reporter} />
        </div>
        {view.skipped.length > 0 && (
          <p className="hint">Not tested, because they cannot be installed here: {view.skipped.join(", ")}</p>
        )}
      </details>
    </div>
  );
}

type Report = { name: string; data: unknown };

export default function ReportForm({ demos, source, onSource, busy, onStart }: {
  demos: Demo[];
  source: string;
  onSource: (id: string) => void;
  busy: boolean;
  onStart: (body: { demo: string } | { own: OwnBug }) => Promise<void>;
}) {
  const [link, setLink] = useState("");
  const [loading, setLoading] = useState(false);
  const [issue, setIssue] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [project, setProject] = useState("");
  const [python, setPython] = useState("3.12");
  const [tz, setTz] = useState("UTC");
  const [packages, setPackages] = useState("");
  const [error, setError] = useState("");

  const demo = demos.find((item) => item.id === source);

  async function loadIssue() {
    setError("");
    setLoading(true);
    try {
      setIssue((await api.issue(link)).text);
    } catch (problem) {
      setError(message(problem));
    } finally {
      setLoading(false);
    }
  }

  async function readReport(file: File | undefined) {
    setReport(null);
    setError("");
    if (!file) return;
    try {
      setReport({ name: file.name, data: JSON.parse(await file.text()) });
    } catch {
      setError("That file is not a FlipPoint report. It is not valid JSON.");
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (source === OWN && !report) {
      setError("Add the reporter's flippoint-report.json.");
      return;
    }
    try {
      await onStart(
        source === OWN
          ? { own: { issue, report: report?.data, project, python, tz, packages } }
          : { demo: source },
      );
    } catch (problem) {
      setError(message(problem));
    }
  }

  return (
    <form onSubmit={submit}>
      <fieldset className="choices">
        <legend>Or start from</legend>
        {[...demos.map(({ id, name }) => ({ id, name })), { id: OWN, name: "My own bug" }].map(({ id, name }) => (
          <label key={id} className={source === id ? "choice chosen" : "choice"}>
            <input
              type="radio"
              name="source"
              value={id}
              checked={source === id}
              onChange={() => {
                onSource(id);
                setError("");
              }}
            />
            {name}
          </label>
        ))}
      </fieldset>

      {demo && <CaseSummary view={demo} />}

      {source === OWN && (
        <div className="fields">
          <label htmlFor="link">
            GitHub issue link <span className="hint">optional</span>
          </label>
          <div className="with-button">
            <input
              id="link"
              value={link}
              onChange={(event) => setLink(event.target.value)}
              placeholder="https://github.com/owner/project/issues/123"
            />
            <button type="button" onClick={loadIssue} disabled={!link.trim() || loading}>
              {loading ? "Loading" : "Load"}
            </button>
          </div>

          <label htmlFor="issue">Issue text</label>
          <textarea id="issue" rows={4} required value={issue} onChange={(event) => setIssue(event.target.value)} />

          <label htmlFor="report">Reporter&apos;s flippoint-report.json</label>
          <input
            id="report"
            type="file"
            accept=".json,application/json"
            aria-describedby="report-help"
            onChange={(event) => readReport(event.target.files?.[0])}
          />
          <p id="report-help" className="hint">
            Send the reporter <a href="/api/capture-script">the capture script</a>. They run{" "}
            <code>python flippoint_capture.py -- python their_app.py</code>
          </p>

          <label htmlFor="project">Project folder on this computer</label>
          <input id="project" required value={project} onChange={(event) => setProject(event.target.value)} />

          <h3>A setup where the app works</h3>
          <div className="two">
            <div>
              <label htmlFor="python">Python</label>
              <input id="python" required value={python} onChange={(event) => setPython(event.target.value)} />
            </div>
            <div>
              <label htmlFor="tz">Timezone</label>
              <input id="tz" required value={tz} onChange={(event) => setTz(event.target.value)} />
            </div>
          </div>
          <label htmlFor="packages">Packages</label>
          <textarea
            id="packages"
            rows={4}
            className="mono"
            value={packages}
            placeholder={"numpy==1.26.4\nclick==8.1.7"}
            onChange={(event) => setPackages(event.target.value)}
          />
        </div>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy || !source}>
        {busy ? "Investigating" : "Investigate"}
      </button>
      <p className="hint">
        The AI service receives the issue, the report without its setup, the project&apos;s source files and the
        package changes. Tavily receives package names, versions and the symptom.
      </p>
    </form>
  );
}

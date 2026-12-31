"use client";

import { useEffect, useRef, useState } from "react";
import { message, type Draft, type Job } from "@/lib/api";

/** The shortest way in: one link, and FlipPoint fills in the rest. */
export function LinkForm({ busy, onRead }: { busy: boolean; onRead: (link: string) => Promise<void> }) {
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await onRead(link);
    } catch (problem) {
      setError(message(problem));
    }
  }
  return (
    <form className="link-form" onSubmit={submit}>
      <label htmlFor="issue-link">Paste a GitHub issue link</label>
      <input
        id="issue-link"
        required
        autoComplete="off"
        value={link}
        onChange={(event) => setLink(event.target.value)}
        placeholder="https://github.com/owner/project/issues/123"
      />
      <button type="submit" className="primary" disabled={busy || !link.trim()}>
        Read the issue
      </button>
      <p className="hint">Works when the issue has Python code that runs by itself. The AI service receives the issue text.</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

const shortLink = (link: string) =>
  link.replace(/^https:\/\/(api\.github\.com\/repos|github\.com)\//, "").replace("/issues/", " issue ");

export function ReadingStage({ job }: { job: Job }) {
  const log = useRef<HTMLOListElement>(null);
  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [job.messages.length]);
  return (
    <section className="stage progress reading" aria-labelledby="stage-title">
      <h2 id="stage-title">{job.state === "waiting" ? "Waiting for another investigation to finish" : "Reading the issue"}</h2>
      <p>{shortLink(job.link)}. Its code runs in a locked-down container with no network.</p>
      <ol ref={log} tabIndex={0} role="log" aria-label="Progress">
        {job.messages.map((text, index) => (
          <li key={index}>{text}</li>
        ))}
      </ol>
    </section>
  );
}

/** Both results side by side. A person decides whether this is the reported bug. */
export function DraftStage({ draft, link, onYes, onNo }: {
  draft: Draft;
  link: string;
  onYes: () => void;
  onNo: () => void;
}) {
  const [sent, setSent] = useState(false);
  return (
    <section className="stage draft" aria-labelledby="stage-title">
      <h2 id="stage-title">Is this the bug?</h2>
      <p>
        {draft.title}{" "}
        <a href={link} target="_blank" rel="noreferrer">
          {shortLink(link)}
        </a>
      </p>
      <pre className="draft-code" tabIndex={0} aria-label="The code from the issue">
        {draft.code.trimEnd()}
      </pre>
      <div className="printed">
        <div className="bad">
          <strong>With the packages of {draft.reporter_date}, the day of the issue</strong>
          <code>{draft.reporter_printed}</code>
        </div>
        <div>
          <strong>With the packages of {draft.working_date}</strong>
          <code>{draft.working_printed}</code>
        </div>
      </div>
      <p>
        {draft.seen_in_issue
          ? "The first result is also written in the issue."
          : "The first result is not written in the issue, so check that it is the same bug."}
      </p>
      <div className="buttons">
        <button
          type="button"
          className="yes"
          disabled={sent}
          onClick={() => {
            setSent(true);
            onYes();
          }}
        >
          Yes, find the cause
        </button>
        <button type="button" className="no" onClick={onNo}>
          No, this is something else
        </button>
      </div>
      <h3>What was filled in for you</h3>
      <ul className="found-facts">
        {draft.facts.map((fact) => (
          <li key={fact.label} className={fact.source === "in the issue" ? "stated" : undefined}>
            <b>
              {fact.label} {fact.value}
            </b>
            <span>{fact.source}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

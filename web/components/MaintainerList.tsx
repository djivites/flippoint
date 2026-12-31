"use client";

import { useEffect, useState } from "react";
import { api, message, type Row } from "@/lib/api";

/** Every investigated issue once, with what to do next. */
export default function MaintainerList({ onOpen }: { onOpen: (id: number) => void }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [problem, setProblem] = useState("");
  const [only, setOnly] = useState<string | null>(null);

  useEffect(() => {
    let here = true;
    api.list().then(
      (found) => here && setRows(found),
      (error) => here && setProblem(message(error)),
    );
    return () => {
      here = false;
    };
  }, []);

  const verdicts = [...new Set(rows?.map((row) => row.verdict))];
  const shown = rows?.filter((row) => only === null || row.verdict === only) ?? [];
  const scored = rows?.filter((row) => row.correct !== null) ?? [];
  return (
    <>
      <section className="stage" aria-labelledby="stage-title">
        <h2 id="stage-title">What to do with each issue</h2>
        <p>
          {rows === null
            ? "Loading"
            : `${rows.length} ${rows.length === 1 ? "issue" : "issues"} investigated. The ones that are ready to finish come first.`}
          {scored.length > 0 &&
            ` ${scored.length} are evaluation cases whose answer was known: ${scored.filter((row) => row.correct).length} of ${scored.length} verdicts are correct.`}
        </p>
        {verdicts.length > 1 && (
          <ul className="tally" aria-label="Show one verdict">
            {verdicts.map((verdict) => (
              <li key={verdict}>
                <button type="button" aria-pressed={only === verdict} onClick={() => setOnly(only === verdict ? null : verdict)}>
                  {verdict}: {rows?.filter((row) => row.verdict === verdict).length}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      {rows !== null && (
        <section className="part" aria-label="Issues">
          {rows.length === 0 ? (
            <p>Nothing has been investigated yet. Choose a demo and press Investigate.</p>
          ) : (
            <div className="scroll">
              <table className="issues">
                <thead>
                  <tr>
                    <th scope="col">Issue</th>
                    <th scope="col">Verdict</th>
                    <th scope="col">Next</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((row) => (
                    <tr key={row.id}>
                      <td>
                        <button type="button" className="open" onClick={() => onOpen(row.id)}>
                          {row.issue}
                        </button>
                        {row.cause && <p className="cause">{row.cause}</p>}
                      </td>
                      <td>
                        {row.verdict}
                        {row.correct === false && <p className="miss">Wrong: the known answer differs</p>}
                      </td>
                      <td>{row.next}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </>
  );
}

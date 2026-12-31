"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import type { Pair, RecordView } from "@/lib/api";
import { CaseSummary } from "./ReportForm";
import { CopyButton, Outcome, ProofRow, Section, Switch } from "./Parts";
import { useWebGL } from "./three";

const Globe3D = dynamic(() => import("./Globe3D"), { ssr: false });

type Actions = {
  busy: boolean;
  onApprove: () => void;
  onEdit: (code: string) => void;
};

function TestPart({ record, busy, onEdit }: { record: RecordView } & Omit<Actions, "onApprove">) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <Section number={2} title="Test">
      {record.attempts.length === 0 && (
        <p>
          {record.test.includes("No AI wrote this test")
            ? "This test runs the issue's own code and compares what it prints. No AI wrote it."
            : "This investigation used a hand-written test."}
        </p>
      )}
      <ol className="attempts">
        {record.attempts.map((attempt) => (
          <li key={attempt.number}>
            <p>
              <span className={attempt.accepted ? "tag good" : "tag bad"}>
                {attempt.accepted ? "Accepted" : "Rejected"}
              </span>
              Attempt {attempt.number}. {attempt.reason}
            </p>
            {!attempt.accepted && (
              <details>
                <summary>Show the rejected test</summary>
                <pre>{attempt.code}</pre>
              </details>
            )}
            {attempt.accepted && attempt.source_quote && (
              <blockquote>
                <p>&ldquo;{attempt.source_quote}&rdquo;</p>
                <footer>From the project&apos;s files. Check that it supports the expected value.</footer>
              </blockquote>
            )}
          </li>
        ))}
      </ol>
      {draft === null ? (
        record.test && (
          <>
            <pre tabIndex={0} aria-label="Test code">{record.test}</pre>
            <button type="button" onClick={() => setDraft(record.test)} disabled={busy}>
              Edit test
            </button>
          </>
        )
      ) : (
        <>
          <label htmlFor="draft">Edit the test</label>
          <textarea
            id="draft"
            className="mono"
            rows={Math.min(24, draft.split("\n").length + 2)}
            spellCheck={false}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          <p className="hint">Your test goes through the proof gate again. Checking it also approves it.</p>
          <div className="buttons">
            <button type="button" className="primary" disabled={busy || !draft.trim()} onClick={() => onEdit(draft)}>
              Check and approve
            </button>
            <button type="button" onClick={() => setDraft(null)}>
              Cancel
            </button>
          </div>
        </>
      )}
    </Section>
  );
}

function PairTable({ pair }: { pair: Pair }) {
  return (
    <div className="pair">
      <h3>{pair.kind === "together" ? "Two causes, both needed" : "Two causes, either one is enough"}</h3>
      <div className="scroll">
        <table>
          <caption>Each combination, tested on the working setup</caption>
          <thead>
            <tr>
              <th scope="col">{pair.first}</th>
              <th scope="col">{pair.second}</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            {pair.table.map((row) => (
              <tr key={`${row.first_on}-${row.second_on}`}>
                {[row.first_on, row.second_on].map((on, index) => (
                  <td key={index}>
                    <Switch on={on} /> {on ? "On" : "Off"}
                  </td>
                ))}
                <td>
                  <Outcome value={row.outcome} runs={row.runs} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="proof">
        <ProofRow base="Reporter's setup, without " on={false} change="both" result={pair.removed} />
      </ul>
    </div>
  );
}

function FlipsPart({ record }: { record: RecordView }) {
  const { flips } = record;
  if (!flips) {
    return (
      <Section number={3} title="Flips">
        <p>Nothing was flipped, because no test was accepted.</p>
      </Section>
    );
  }
  const found = flips.tested.find((flip) => flip.status === "switch");
  const others = flips.tested.filter((flip) => flip !== found);
  return (
    <Section number={3} title="Flips">
      <ul className="proof">
        <ProofRow base="Working setup" on={false} change="" result={flips.working} />
        {found?.added && (
          <ProofRow base="Working setup, plus " on change={found.text} result={found.added} />
        )}
        <ProofRow base="Reporter's setup" on change="" result={flips.reporter} />
        {found?.removed && (
          <ProofRow base="Reporter's setup, without " on={false} change={found.text} result={found.removed} />
        )}
      </ul>
      {flips.failure && (
        <p className="hint">
          The failure: <code>{flips.failure}</code>
        </p>
      )}
      {flips.pair && <PairTable pair={flips.pair} />}
      {flips.pair_note && <p>{flips.pair_note}</p>}
      {others.length > 0 && (
        <details open={!found && !flips.pair}>
          <summary>Tested, and not the switch ({others.length})</summary>
          <ul className="plain">
            {others.map((flip) => (
              <li key={flip.text}>
                <span className="mono">{flip.text}</span>
                <span className="hint">
                  {" "}
                  {flip.status}
                  {flip.note && `. ${flip.note}`}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Section>
  );
}

function Offsets({ point }: { point: NonNullable<RecordView["flip_point"]> }) {
  const webgl = useWebGL();
  const start = point.offsets.find((item) => item.starts) ?? point.offsets[0];
  const [facing, setFacing] = useState(start?.minutes ?? 0);
  return (
    <div className="flip-point">
      {webgl && (
        <figure className="globe">
          <Globe3D meridians={point.offsets} facing={facing} />
          <figcaption className="hint">
            Each line is a tested offset, drawn at 15° per hour. Drag to turn. Real time zones follow borders.
          </figcaption>
        </figure>
      )}
      <div>
        <p className="big">{point.label ? `${point.label}, passes at ${point.passes}` : point.note}</p>
        <ol className="offsets" aria-label="Tested offsets">
          {point.offsets.map((item) => (
            <li key={item.label} className={item.starts ? "starts" : undefined}>
              <button type="button" aria-pressed={item.minutes === facing} onClick={() => setFacing(item.minutes)}>
                <Outcome value={item.outcome} />
                <span className="offset">{item.label}</span>
                {item.starts && <span className="starts-here">starts here</span>}
              </button>
            </li>
          ))}
        </ol>
        {point.label && (
          <p className="hint">
            This holds for the input and time in this test. With others, the boundary can move.
            {point.places.length > 0 && ` Expected to be affected, not tested: ${point.places.join(", ")}.`}
          </p>
        )}
      </div>
    </div>
  );
}

/** One box per difference. The filled box is the switch, at the place where it is tested. */
function OrderRow({ label, place, of }: { label: string; place: number; of: number }) {
  return (
    <p className="order-row">
      <span>{label}</span>
      <span className="order-boxes" aria-hidden="true">
        {Array.from({ length: of }, (_, index) => (
          <i key={index} className={index + 1 === place ? "here" : index + 1 < place ? "before" : undefined} />
        ))}
      </span>
      <strong>
        {place} of {of}
      </strong>
    </p>
  );
}

function CardPart({ record, busy, onApprove }: { record: RecordView } & Omit<Actions, "onEdit">) {
  const { flips, flip_point: point, workaround, location, search_order: order } = record;
  const sources = record.suspects.filter((suspect) => suspect.link);
  const noEvidence = record.suspects.filter((suspect) => suspect.reason === "no evidence found");
  return (
    <Section number={4} title="Proof card">
      <div className={record.found ? "card found" : "card"}>
        <h3 className="verdict">{record.verdict}</h3>
        {record.found && flips && <p className="cause">{flips.cause}</p>}
        <p>{record.meaning}</p>
        {record.needs_human_check && (
          <p className="warning">Needs human check. The AI wrote this test, so a maintainer must approve it.</p>
        )}
        {record.missing.length > 0 && (
          <>
            <h4>Still missing</h4>
            <ul>
              {record.missing.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </>
        )}
        {point && (
          <>
            <h4>Flip point</h4>
            <Offsets point={point} />
          </>
        )}
        {workaround && (
          <>
            <h4>Workaround</h4>
            <div className="copy">
              <code>{workaround.setting}</code>
              <CopyButton text={workaround.setting} label="workaround" />
            </div>
            <p className="hint">
              {workaround.works ? "Passed 3 of 3 on the reporter's setup." : "This did not work on the reporter's setup."}
              {workaround.changes_time && " Changing TZ affects every time the app shows."}
            </p>
          </>
        )}
        {location && (
          <>
            <h4>Where to look: suspected, not proven</h4>
            <pre>{`${location.file}, line ${location.line}\n${location.text.trim()}`}</pre>
            <p className="hint">{location.reason}</p>
          </>
        )}
        {record.notes.map((note) => (
          <p key={note}>{note}</p>
        ))}
        {sources.length > 0 && (
          <>
            <h4>Sources, found with Tavily</h4>
            {order && (
              <div className="order">
                <OrderRow label="Order from the search" place={order.place} of={order.of} />
                <OrderRow label="Order without a search" place={order.without_search} of={order.of} />
                <p className="hint">
                  {order.name} was tested {order.place === 1 ? "first" : `number ${order.place}`}.{" "}
                  {order.without_search > order.place
                    ? `Without the search, it would have been number ${order.without_search} of ${order.of}.`
                    : order.without_search === order.place
                      ? "The search did not change its place here."
                      : "Here the search made it later, not earlier."}{" "}
                  The order never decides the verdict.
                </p>
              </div>
            )}
            <ul className="plain">
              {sources.map((suspect) => (
                <li key={suspect.text}>
                  <a href={suspect.link ?? undefined} target="_blank" rel="noreferrer">
                    {suspect.text}
                  </a>
                  <span className="hint"> {suspect.reason}</span>
                </li>
              ))}
            </ul>
          </>
        )}
        {noEvidence.length > 0 && (
          <details>
            <summary>No evidence found ({noEvidence.length})</summary>
            <p className="mono">{noEvidence.map((suspect) => suspect.text).join("\n")}</p>
          </details>
        )}
        {flips && flips.untested.length > 0 && (
          <details>
            <summary>Not tested ({flips.untested.length})</summary>
            <p className="mono">{flips.untested.join("\n")}</p>
          </details>
        )}
        {record.rerun && (
          <>
            <h4>Run the proof again</h4>
            <div className="copy">
              <code>{record.rerun}</code>
              <CopyButton text={record.rerun} label="command" />
            </div>
          </>
        )}
        {record.approved && (
          <>
            <p className="approved">Test approved by a maintainer.</p>
            {flips && (
              <>
                <a className="button" href={`/api/investigations/${record.id}/test-file`} download="test_issue.py">
                  Download the test
                </a>
                <p className="hint">Add it to the project, so that this bug cannot come back unnoticed.</p>
              </>
            )}
          </>
        )}
        {record.can_approve && (
          <>
            <button type="button" className="primary" onClick={onApprove} disabled={busy}>
              Approve test
            </button>
            <p className="hint">
              Approve if this is the reported failure and the expected value is right.
            </p>
          </>
        )}
      </div>
    </Section>
  );
}

export default function Result({ record, ...actions }: { record: RecordView } & Actions) {
  return (
    <>
      <details className="part">
        <summary>Show the report behind this result</summary>
        <CaseSummary view={record.case} />
      </details>
      <TestPart key={record.id} record={record} busy={actions.busy} onEdit={actions.onEdit} />
      <FlipsPart record={record} />
      <CardPart record={record} busy={actions.busy} onApprove={actions.onApprove} />
    </>
  );
}

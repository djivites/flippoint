"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, message, type Demo, type Job, type OwnBug, type RecordView, type Summary } from "@/lib/api";
import { DraftStage, LinkForm, ReadingStage } from "./FromGitHub";
import HowItWorks from "./HowItWorks";
import MaintainerList from "./MaintainerList";
import { Section, Switch } from "./Parts";
import ReportForm from "./ReportForm";
import Result from "./Result";
import { IdleStage, ResultStage, RunStage } from "./Stage";

const POLL_MS = 700;

export default function Workbench() {
  const router = useRouter();
  const search = useSearchParams();
  const recordId = search.get("record");
  const jobId = search.get("job");
  const listing = search.get("list") !== null && !jobId && !recordId;

  const [demos, setDemos] = useState<Demo[]>([]);
  const [recent, setRecent] = useState<Summary[]>([]);
  const [record, setRecord] = useState<RecordView | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const [source, setSource] = useState("invoice");
  const [guess, setGuess] = useState<{ issue: string; text: string } | null>(null);

  const busy = jobId !== null && !(job?.id === jobId && (job.state === "failed" || job.draft !== null));
  const demo = demos.find((item) => item.id === source);
  const shownJob = job?.id === jobId ? job : null;
  const shownRecord = record && String(record.id) === recordId ? record : null;

  useEffect(() => {
    api.demos().then(setDemos, (problem) => setError(message(problem)));
  }, []);

  useEffect(() => {
    let current = true;
    api.recent().then((items) => current && setRecent(items), () => {});
    if (recordId) {
      api.record(recordId).then(
        (view) => {
          if (!current) return;
          setRecord(view);
          setError("");
        },
        (problem) => current && setError(message(problem)),
      );
    }
    return () => {
      current = false;
    };
    // jobId is listed so that an approval of the same record loads its new state.
  }, [recordId, jobId]);

  useEffect(() => {
    if (!jobId) return;
    let timer: ReturnType<typeof setTimeout>;
    let current = true;
    async function poll(id: string) {
      try {
        const next = await api.job(id);
        if (!current) return;
        setJob(next);
        setError("");
        if (next.state === "done" && next.record !== null) {
          router.replace(`/?record=${next.record}`);
          return;
        }
        if (next.state === "failed" || next.draft) return;
      } catch (problem) {
        if (!current) return;
        setError(message(problem));
      }
      timer = setTimeout(() => poll(id), POLL_MS);
    }
    poll(jobId);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [jobId, router]);

  const follow = useCallback(
    (started: Job) => {
      setJob(started);
      setError("");
      router.push(`/?job=${started.id}`);
      window.scrollTo({ top: 0 });
    },
    [router],
  );

  const start = async (body: { demo: string } | { own: OwnBug }) => follow(await api.start(body));
  const chooseSource = (id: string) => {
    setSource(id);
    setGuess(null);
    if (recordId || jobId || listing) router.push("/");
  };
  const act = (request: Promise<Job>) => request.then(follow, (problem) => setError(message(problem)));

  return (
    <div className="page">
      <header>
        <h1>
          <button type="button" onClick={() => chooseSource(source || "invoice")}>
            <Switch on />
            FlipPoint
          </button>
        </h1>
        <p>Find the setting that turns a bug on, and prove it.</p>
        <button type="button" className="to-list" aria-current={listing ? "page" : undefined} onClick={() => router.push("/?list")}>
          All issues
        </button>
      </header>

      <div className="columns">
        <aside>
          <Section number={1} title="Report">
            <LinkForm
              busy={busy}
              onRead={async (link) => {
                follow(await api.readIssue(link));
                setSource("");
              }}
            />
            <ReportForm demos={demos} source={source} onSource={chooseSource} busy={busy} onStart={start} />
          </Section>
          {recent.length > 0 && (
            <nav aria-label="Past investigations" className="past">
              <h2>Past investigations</h2>
              <ul className="plain">
                {recent.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className="row"
                      aria-current={String(item.id) === recordId ? "true" : undefined}
                      onClick={() => router.push(`/?record=${item.id}`)}
                    >
                      <span>{item.issue}</span>
                      <span className="hint">
                        {item.id}. {item.verdict}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </aside>

        <main>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {listing ? (
            <MaintainerList onOpen={(id) => router.push(`/?record=${id}`)} />
          ) : jobId ? (
            shownJob?.state === "failed" ? (
              <section className="stage progress">
                <h2>Stopped, no verdict</h2>
                <p className="error" role="alert">
                  {shownJob.error}
                </p>
                <button
                  type="button"
                  onClick={() => (shownJob.link ? chooseSource("invoice") : router.back())}
                >
                  Go back
                </button>
              </section>
            ) : (
              shownJob &&
              (shownJob.draft ? (
                <DraftStage
                  draft={shownJob.draft}
                  link={shownJob.case?.link ?? ""}
                  onYes={() => act(api.start({ read: shownJob.id }))}
                  onNo={() => chooseSource("invoice")}
                />
              ) : shownJob.link ? (
                <ReadingStage job={shownJob} />
              ) : (
                <RunStage job={shownJob} />
              ))
            )
          ) : shownRecord ? (
            <ResultStage
              key={shownRecord.id}
              record={shownRecord}
              guess={guess?.issue === shownRecord.case.issue ? guess.text : null}
            />
          ) : (
            !recordId && (
              <IdleStage
                view={demo}
                guess={guess?.text ?? null}
                onGuess={(text) => setGuess(text && demo ? { issue: demo.issue, text } : null)}
              />
            )
          )}
          {!jobId && shownRecord && (
            <Result
              record={shownRecord}
              busy={busy}
              onApprove={() => act(api.approve(shownRecord.id))}
              onEdit={(code) => act(api.editTest(shownRecord.id, code))}
            />
          )}
          {!jobId && !recordId && !listing && <HowItWorks />}
        </main>
      </div>
    </div>
  );
}

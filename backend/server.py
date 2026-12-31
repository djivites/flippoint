"""The web backend. Start it with api.py.

It serves the JSON API under /api and the built page from web/out at the same address.
"""

import logging
import re
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.from_github import Draft, LinkError, draft_from_link
from backend.investigation import Tell, approve, investigate, rerun_command, retest, save
from backend.models import Case, Report, Result, Run, Setup, Verdict
from backend.paths import RESULTS, ROOT
from backend.proof.cities import CITIES, city_list, run_city, test_file, timezone_cause
from backend.proof.flip_point import expected_places, label
from backend.proof.flips import list_differences, summarize
from backend.proof.gate import crash_in
from backend.proof.runner import Runner
from backend.services.ai import AI, AIError
from backend.services.github_issue import IssueError, api_url, load_issue
from backend.services.research import Research
from backend.storage.cache import Cache
from backend.storage.store import Record, Store
from backend.triage import known_answer, triage

HOST, PORT = "127.0.0.1", 8000
PAGE = ROOT / "web" / "out"
DEMOS = {
    "invoice": ("Timezone", ROOT / "demo" / "invoice" / "case.json"),
    "flask_site": ("Real issue", ROOT / "demo" / "flask_site" / "case.json"),
    "totals": ("Package", ROOT / "demo" / "totals" / "case.json"),
    "sessions": ("Two causes", ROOT / "demo" / "sessions" / "case.json"),
}
MEANING = {
    Verdict.SWITCH_FOUND: "This turns the bug on and off. It was proven both ways.",
    Verdict.SWITCH_NOT_FOUND: "The bug is real on the reporter's setup, but no one or two differences explain it.",
    Verdict.FAILS_EVERYWHERE: "The test fails on the working setup too, so the environment is not the cause.",
    Verdict.NEED_INFO: "The symptom or the expected value is not confirmed yet.",
    Verdict.NOT_REPRODUCED: "No test could show the bug on the reporter's setup.",
    Verdict.FLAKY: "Identical runs gave different results, so nothing can be proven.",
    Verdict.COULD_NOT_TEST: "One of the setups could not be rebuilt in a container.",
}
MAX_JOBS = 50
log = logging.getLogger("flippoint")


class Job(BaseModel):
    id: str
    state: str = "waiting"  # waiting, running, done or failed
    messages: list[str] = []
    record: int | None = None
    error: str = ""
    link: str = ""  # Set when the job reads a GitHub issue.
    draft: dict | None = None  # What was found there.
    case: dict | None = None  # so the page can draw the switches while the tests run


class Jobs:
    """Runs one investigation at a time, because each one already starts several containers."""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._drafts: dict[str, Draft] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(1)

    def start(self, work: Callable[[Tell], int | Draft], case: Case | None = None, link: str = "") -> Job:
        job = Job(id=uuid.uuid4().hex, case=case and case_view(case), link=link)
        with self._lock:
            finished = [key for key, old in self._jobs.items() if old.state in ("done", "failed")]
            for key in finished[:max(0, len(self._jobs) + 1 - MAX_JOBS)]:
                del self._jobs[key]
                self._drafts.pop(key, None)
            self._jobs[job.id] = job
        self._pool.submit(self._run, job, work)
        return job

    def _run(self, job: Job, work: Callable[[Tell], int | Draft]) -> None:
        job.state = "running"
        try:
            made = work(job.messages.append)
            if isinstance(made, Draft):
                self._drafts[job.id] = made
                job.case, job.draft = case_view(made.case), made.model_dump(exclude={"case", "folder"})
            else:
                job.record = made
            job.state = "done"
        except (AIError, Rejected, LinkError, IssueError) as error:
            job.error, job.state = str(error), "failed"
        except Exception as error:
            log.exception("Investigation failed")
            job.error, job.state = f"Something went wrong ({type(error).__name__}). See the server log.", "failed"

    def get(self, number: str) -> Job | None:
        return self._jobs.get(number)

    def draft(self, number: str) -> Draft | None:
        return self._drafts.get(number)


class Rejected(Exception):
    """An edited test did not pass the proof gate."""


class OwnBug(BaseModel):
    issue: str = Field(max_length=20_000)
    report: dict
    project: str
    python: str
    tz: str
    packages: str = ""


class NewInvestigation(BaseModel):
    demo: str | None = None
    own: OwnBug | None = None
    # The job that read a GitHub issue. Sending it means a person agreed that this is the reported bug.
    read: str | None = None


class EditedTest(BaseModel):
    code: str = Field(max_length=20_000)


class City(BaseModel):
    city: str


class IssueLink(BaseModel):
    link: str


def packages_from_text(text: str) -> dict[str, str]:
    packages = {}
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        name, equals, version = line.partition("==")
        if not equals or not name.strip() or not version.strip():
            raise ValueError(f"Write each package as name==version. This line is different: {line}")
        packages[name.strip()] = version.strip()
    return packages


def problems(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg'].removeprefix('Value error, ')}"
                     for e in error.errors()[:3])


def own_case(own: OwnBug) -> Case:
    """Check the form. Every problem becomes a message the page can show."""
    if not own.issue.strip():
        raise HTTPException(400, "Add the issue text.")
    try:
        report = Report.model_validate(own.report)
    except ValidationError as error:
        raise HTTPException(400, f"That file is not a FlipPoint report. {problems(error)}") from error
    folder = own.project.strip().strip('"')
    project = Path(folder).expanduser()
    if not folder or not project.is_dir():
        raise HTTPException(400, "That project folder does not exist on this computer.")
    try:
        working = Setup(python=own.python.strip(), tz=own.tz.strip(), packages=packages_from_text(own.packages))
    except ValidationError as error:
        raise HTTPException(400, f"Working setup: {problems(error)}") from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return Case(issue=own.issue.strip(), project=str(project.resolve()), working=working, report=report)


def runs_view(runs: list[Run]) -> dict:
    return {"outcome": summarize(runs), "runs": len(runs)}


def case_view(case: Case) -> dict:
    report = case.report
    crash = crash_in(report.output)
    return {"issue": case.issue, "link": case.link, "note": case.note, "crash": re.sub(r" \([^()]*[/\\][^()]*\)$", "", ": ".join(filter(None, crash or ()))),
            "expected": report.expected, "actual": report.actual, "command": report.command,
            "skipped": report.skipped_packages, "working": case.working.model_dump(),
            "reporter": report.setup.model_dump(),
            "switches": [{"text": str(d), **d.model_dump()}
                         for d in list_differences(case.working, report.setup)]}


def accepted_test(record: Record) -> str | None:
    """The code of the test behind the proof."""
    for attempt in reversed(record.result.attempts):
        if attempt.accepted:
            return attempt.code
    path = Path(record.case.test) if record.case.test else None
    return path.read_text(encoding="utf-8") if path and path.is_file() else None


def search_order(result: Result) -> dict | None:
    """Where the search put the proven package, and where it would have been without the search."""
    switch = result.flips.switch if result.flips else None
    ranked = [s.difference.name for s in result.suspects]
    if switch is None or switch.kind != "package" or switch.name not in result.plain_order \
            or not any(s.link for s in result.suspects):
        return None
    return {"name": switch.name, "place": ranked.index(switch.name) + 1,
            "without_search": result.plain_order.index(switch.name) + 1, "of": len(ranked)}


def record_view(record: Record) -> dict:
    """Everything the page shows, already worded, so the rules stay in Python."""
    result, flips, point = record.result, record.result.flips, record.result.flip_point
    accepted = accepted_test(record)
    view = {
        "id": record.id, "created": record.created, "case": case_view(record.case),
        "verdict": result.verdict.value, "meaning": MEANING[result.verdict],
        "found": result.verdict is Verdict.SWITCH_FOUND, "needs_human_check": result.needs_human_check,
        "approved": result.approved, "can_approve": flips is not None and not result.approved,
        "missing": result.facts.missing if result.facts and result.verdict is Verdict.NEED_INFO else [],
        "symptom": result.facts.symptom if result.facts else None, "notes": result.notes,
        "attempts": [a.model_dump() for a in result.attempts],
        "test": accepted or (result.attempts[-1].code if result.attempts else ""),
        "suspects": [{"text": str(s.difference), "reason": s.reason, "link": s.link} for s in result.suspects],
        "search_order": search_order(result),
        "flips": None, "flip_point": None, "location": None, "workaround": None, "rerun": None,
        "cities": city_list() if timezone_cause(flips) else [],
    }
    if flips:
        pair = flips.pair
        view["rerun"] = rerun_command(Path(record.folder))
        view["flips"] = {
            "working": runs_view(flips.working_runs), "reporter": runs_view(flips.reporter_runs),
            "failure": next((r.message.splitlines()[0] for r in flips.reporter_runs if r.message), ""),
            "tested": [{"text": str(f.difference), "status": f.status,
                        "note": f.note.strip().splitlines()[-1][:300] if f.note.strip() else "",
                        "added": runs_view(f.added) if f.removed else None,
                        "removed": runs_view(f.removed) if f.removed else None} for f in flips.flips],
            "untested": [str(d) for d in flips.untested], "cause": flips.cause_text,
            "pair_note": flips.pair_note,
            "pair": pair and {
                "kind": pair.kind, "first": str(pair.first), "second": str(pair.second),
                "table": [{"first_on": row.first_on, "second_on": row.second_on, **runs_view(row.runs)}
                          for row in pair.table],
                "removed": runs_view(pair.removed)}}
    if point:
        view["flip_point"] = {
            "label": label(point.fails_at) if point.fails_at is not None else None, "note": point.note,
            "passes": label(point.passes_at) if point.passes_at is not None else None,
            "places": expected_places(point),
            "offsets": [{"label": label(t.minutes), "minutes": t.minutes, "outcome": t.outcome, "starts": t.minutes == point.fails_at}
                        for t in point.tested]}
    if result.workaround:
        view["workaround"] = {"setting": result.workaround.setting, "works": result.workaround.works,
                              "changes_time": "TZ=" in result.workaround.setting}
    if result.location:
        view["location"] = result.location.model_dump()
    return view


def new_folder() -> Path:
    return RESULTS / f"web-{datetime.now():%Y%m%d-%H%M%S-%f}"


def optional_ai() -> AI | None:
    """Repeating a proof needs no AI. Without it, only the suggested line is missing."""
    try:
        return AI(Cache())
    except AIError:
        return None


def create_app(store: Store | None = None, jobs: Jobs | None = None) -> FastAPI:
    load_dotenv(ROOT / ".env")
    store, jobs = store or Store(), jobs or Jobs()
    one_city = threading.Lock()  # Each city starts three containers.
    app = FastAPI(title="FlipPoint")
    # The server reads local folders and starts containers. These two checks stop other
    # websites from using it through the visitor's browser.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def only_our_page(request: Request, call_next):
        if request.method != "GET" and "x-flippoint" not in request.headers:
            return JSONResponse({"detail": "This request did not come from the FlipPoint page."}, 403)
        return await call_next(request)

    def record_or_404(number: int) -> Record:
        record = store.get(number)
        if record is None:
            raise HTTPException(404, "There is no investigation with that number.")
        return record

    @app.get("/api/demos")
    def demos() -> list[dict]:
        return [{"id": key, "name": name,
                 **case_view(Case.model_validate_json(path.read_text(encoding="utf-8")))}
                for key, (name, path) in DEMOS.items()]

    @app.post("/api/issue")
    def issue(body: IssueLink) -> dict:
        try:
            return {"text": load_issue(body.link)}
        except IssueError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/read-issue", status_code=202)
    def read_issue(body: IssueLink) -> Job:
        """Fill in everything from the link, and run the issue's code in both setups."""
        try:
            link = api_url(body.link)
        except IssueError as error:
            raise HTTPException(400, str(error)) from error
        return jobs.start(lambda tell: draft_from_link(body.link, new_folder(), AI(Cache()), tell), link=link)

    @app.get("/api/capture-script")
    def capture_script() -> FileResponse:
        return FileResponse(ROOT / "capture" / "flippoint_capture.py", filename="flippoint_capture.py",
                            media_type="text/x-python")

    @app.post("/api/investigations", status_code=202)
    def start(body: NewInvestigation) -> Job:
        if body.demo in DEMOS:
            path = DEMOS[body.demo][1]
            case, folder = Case.model_validate_json(path.read_text(encoding="utf-8")), path.parent
        elif body.own:
            case, folder = own_case(body.own), ROOT
        elif body.read:
            draft = jobs.draft(body.read)
            if draft is None:
                raise HTTPException(404, "That issue is no longer loaded. Paste its link again.")
            case, folder = draft.case.model_copy(update={"test_confirmed": True}), ROOT
        else:
            raise HTTPException(400, "Choose a demo or describe your own bug.")

        def work(tell: Tell) -> int:
            cache, output = Cache(), new_folder()
            result = investigate(case, folder, output, AI(cache), Research(cache), tell=tell)
            return save(case, folder, output, result, store)
        return jobs.start(work, case)

    @app.get("/api/jobs/{number}")
    def job(number: str) -> Job:
        found = jobs.get(number)
        if found is None:
            raise HTTPException(404, "That investigation is no longer running.")
        return found

    @app.get("/api/investigations")
    def recent() -> list[dict]:
        return [{"id": r.id, "created": r.created, "issue": r.result.issue.splitlines()[0][:120],
                 "verdict": r.result.verdict.value}
                for r in store.recent(200) if known_answer(Path(r.folder)) is None][:20]

    @app.get("/api/list")
    def everything() -> list[dict]:
        return triage(store.recent(1000))

    @app.get("/api/investigations/{number}")
    def one(number: int) -> dict:
        return record_view(record_or_404(number))

    @app.post("/api/investigations/{number}/city")
    def city(number: int, body: City) -> dict:
        """Run the accepted test now, on the reporter's setup, in another city's timezone."""
        record = record_or_404(number)
        if body.city not in CITIES:
            raise HTTPException(400, "Choose a city from the list.")
        if timezone_cause(record.result.flips) is None:
            raise HTTPException(400, "The timezone is not the switch in this investigation.")
        project, test = Path(record.case.project), Path(record.case.test or "")
        if not project.is_dir() or not test.is_file():
            raise HTTPException(400, "The project or its test is no longer on this computer.")
        if not one_city.acquire(blocking=False):
            raise HTTPException(409, "Another city is still running. Try again in a moment.")
        try:
            runner = Runner(project, test)
            runner.crash = crash_in(record.case.report.output)
            return run_city(runner, record.case, record.result.flips, body.city)
        finally:
            one_city.release()

    @app.get("/api/investigations/{number}/test-file")
    def download_test(number: int) -> Response:
        record = record_or_404(number)
        code = accepted_test(record)
        if not record.result.approved or record.result.flips is None or code is None:
            raise HTTPException(400, "A maintainer must approve the test first.")
        workaround = record.result.workaround
        text = test_file(record.case, record.result.flips, code,
                         workaround.setting if workaround and workaround.works else "")
        return Response(text, media_type="text/x-python",
                        headers={"Content-Disposition": 'attachment; filename="test_issue.py"'})

    @app.post("/api/investigations/{number}/approve", status_code=202)
    def approve_test(number: int) -> Job:
        record = record_or_404(number)
        if record.result.flips is None:
            raise HTTPException(400, "There is no accepted test to approve.")

        def work(tell: Tell) -> int:
            approve(record, store, tell=tell, ai=optional_ai())
            return number
        return jobs.start(work, record.case)

    @app.post("/api/investigations/{number}/test", status_code=202)
    def edit_test(number: int, body: EditedTest) -> Job:
        record = record_or_404(number)

        def work(tell: Tell) -> int:
            new, reason = retest(record, body.code, new_folder(), store, tell=tell, ai=optional_ai())
            if new is None:
                raise Rejected(f"The proof gate rejected your test. {reason}")
            return new
        return jobs.start(work, record.case)

    if PAGE.is_dir():
        app.mount("/", StaticFiles(directory=PAGE, html=True))
    return app


def main() -> None:
    if not PAGE.is_dir():
        print("The page is not built yet. Run: npm --prefix web ci, then npm --prefix web run build")
    print(f"FlipPoint is at http://{HOST}:{PORT}")
    uvicorn.run(create_app(), host=HOST, port=PORT, log_level="warning")

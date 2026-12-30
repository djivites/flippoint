"""The FlipPoint page: streamlit run app.py"""

import html
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from pydantic import ValidationError

from ai import AI, AIError
from cache import Cache
from flip_point import expected_places, label
from flippoint import RESULTS, ROOT, approve, investigate, rerun_command, save
from flips import summarize
from github_issue import IssueError, load_issue
from models import Case, Flip, Report, Result, Setup, Verdict
from research import Research
from store import Record, Store

DEMOS = {"Timezone demo": ROOT / "demo" / "invoice" / "case.json",
         "Package demo": ROOT / "demo" / "totals" / "case.json"}
OWN = "My own bug"
MEANING = {
    Verdict.SWITCH_FOUND: "One difference turns the bug on and off. It was proven both ways.",
    Verdict.SWITCH_NOT_FOUND: "The bug is real on the reporter's setup, but no single difference explains it.",
    Verdict.FAILS_EVERYWHERE: "The test fails on the working setup too, so the environment is not the cause.",
    Verdict.NEED_INFO: "The symptom or the expected value is not confirmed yet.",
    Verdict.NOT_REPRODUCED: "No test could show the bug on the reporter's setup.",
    Verdict.FLAKY: "Identical runs gave different results, so nothing can be proven.",
    Verdict.COULD_NOT_TEST: "One of the setups could not be rebuilt in a container.",
}
STYLE = """<style>
.fp-strip{display:flex;flex-wrap:wrap;gap:4px;padding:2px 0 8px}
.fp-cell{flex:1 0 68px;border-radius:6px;padding:8px 4px;text-align:center;font-size:13px;line-height:1.4;
  font-variant-numeric:tabular-nums}
.fp-cell b{display:block;font-size:12px}
.fp-pass{background:#e3f3ea;color:#14532d}.fp-fail{background:#fbe4df;color:#8a1f11}
.fp-other{background:#eceff3;color:#1c2430}
.fp-edge{box-shadow:inset 4px 0 0 #1f5fbf}
</style>"""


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


def packages_to_text(packages: dict[str, str]) -> str:
    return "\n".join(f"{name}=={version}" for name, version in packages.items())


def problems(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:3])


def load_link() -> None:
    """Runs before the page is drawn, so it may change the issue box."""
    try:
        st.session_state["own_issue"] = load_issue(st.session_state["own_link"])
        st.session_state["link_message"] = ("success", "Issue loaded. Check the text below.")
    except IssueError as error:
        st.session_state["link_message"] = ("error", str(error))


def report_input() -> tuple[Case, Path] | None:
    """Part 1. Returns the case and its folder when it is complete."""
    choice = st.segmented_control("Start from", [*DEMOS, OWN], default="Timezone demo", key="source")
    if choice in DEMOS:
        path = DEMOS[choice]
        case = Case.model_validate_json(path.read_text(encoding="utf-8"))
        with st.container(border=True):
            st.caption("Issue")
            st.text(case.issue)
            show_report(case.report, case.working)
        return case, path.parent
    if choice != OWN:
        return None

    link, button = st.columns([4, 1], vertical_alignment="bottom")
    link.text_input("GitHub issue link (optional)", key="own_link",
                    placeholder="https://github.com/owner/project/issues/123")
    button.button("Load issue", on_click=load_link, width="stretch")
    if "link_message" in st.session_state:
        kind, message = st.session_state.pop("link_message")
        getattr(st, kind)(message)
    issue = st.text_area("Issue text", key="own_issue", height=120)
    uploaded = st.file_uploader(
        "The reporter's flippoint-report.json", type="json",
        help="The reporter creates it with: python flippoint_capture.py -- python their_app.py")
    folder = st.text_input("Project folder on this computer", key="own_folder")
    st.markdown("**A setup where the app works**")
    left, right = st.columns([1, 2])
    python = left.text_input("Python version", "3.12", key="own_python")
    zone = left.text_input("Timezone", "UTC", key="own_tz")
    packages = right.text_area("Packages, one name==version per line", key="own_packages", height=124)

    report = None
    if uploaded:
        try:
            report = Report.model_validate_json(uploaded.getvalue())
        except ValidationError as error:
            st.error(f"That file is not a FlipPoint report. {problems(error)}")
    if not (issue.strip() and report and folder.strip()):
        st.caption("Add the issue text, the report and the project folder to continue.")
        return None
    project = Path(folder.strip().strip('"')).expanduser()
    if not project.is_dir():
        st.error("That project folder does not exist.")
        return None
    try:
        working = Setup(python=python.strip(), packages=packages_from_text(packages), tz=zone.strip())
    except ValidationError as error:
        st.error(problems(error))
        return None
    except ValueError as error:
        st.error(str(error))
        return None
    with st.container(border=True):
        show_report(report, working)
    return Case(issue=issue.strip(), project=str(project.resolve()), working=working, report=report), ROOT


def show_report(report: Report, working: Setup) -> None:
    expected, actual, command = st.columns(3)
    expected.caption("Expected")
    expected.text(report.expected or "not given")
    actual.caption("Got")
    actual.text(report.actual or "not given")
    command.caption("Command")
    command.text(report.command or "not given")
    with st.expander("Both setups"):
        good, bad = st.columns(2)
        for column, title, setup in ((good, "Working setup", working), (bad, "Reporter's setup", report.setup)):
            column.caption(title)
            column.code(f"Python {setup.python}\nTZ={setup.tz}\n{packages_to_text(setup.packages)}", language=None)
        if report.skipped_packages:
            st.caption("Not tested, because they cannot be installed here:")
            st.text(", ".join(report.skipped_packages))


def run(case: Case, folder: Path, store: Store) -> int | None:
    """Investigate with live progress. Returns the saved record's number."""
    output = RESULTS / f"page-{datetime.now():%Y%m%d-%H%M%S-%f}"
    cache = Cache()
    with st.status("Investigating. New container images can take a minute to build.", expanded=True) as status:
        try:
            result = investigate(case, folder, output, AI(cache), Research(cache), tell=st.text)
        except AIError as error:
            status.update(label="Stopped, no verdict", state="error")
            st.text(str(error))
            return None
        status.update(label=f"Finished with {cache.calls} new AI and search requests",
                      state="complete", expanded=False)
    return save(case, folder, output, result, store)


def show_test(result: Result) -> None:
    if not result.attempts:
        st.text("A hand-written test was used.")
    for attempt in result.attempts:
        with st.container(border=True):
            st.markdown(f"**Attempt {attempt.number}: {'accepted' if attempt.accepted else 'rejected'}**")
            st.text(attempt.reason)
            if attempt.accepted:
                st.code(attempt.code, language="python")
                st.caption("Source of the expected value. Check that it supports the test.")
                st.text(f"“{attempt.source_quote}”")
            else:
                with st.expander("Rejected test"):
                    st.code(attempt.code, language="python")


def show_flip(flip: Flip) -> None:
    names = {"switch": "Switch", "partial": "Partial evidence", "no effect": "No effect",
             "could not test": "Could not test"}
    with st.container(border=True):
        name, status = st.columns([3, 1])
        name.text(str(flip.difference))
        status.markdown(f"**{names[flip.status]}**")
        if flip.removed:
            on, off = st.columns(2)
            on.text(f"Added to the working setup: {summarize(flip.added)}, {len(flip.added)} runs")
            off.text(f"Removed from the reporter's setup: {summarize(flip.removed)}, {len(flip.removed)} runs")
        if flip.note:
            st.text(flip.note.splitlines()[-1][:300])


def show_flips(result: Result) -> None:
    flips = result.flips
    if flips is None:
        st.text("Nothing was flipped, because no test was accepted.")
        return
    good, bad = st.columns(2)
    good.metric("Working setup", summarize(flips.working_runs), border=True)
    bad.metric("Reporter's setup", summarize(flips.reporter_runs), border=True)
    st.caption(f"Each setup ran {len(flips.working_runs)} times.")
    for flip in flips.flips:
        show_flip(flip)


def show_offsets(result: Result) -> None:
    point = result.flip_point
    cells = []
    for item in point.tested:
        kind = {"PASS": "pass", "FAIL": "fail"}.get(item.outcome, "other")
        edge = " fp-edge" if item.minutes == point.fails_at else ""
        cells.append(f'<div class="fp-cell fp-{kind}{edge}">{html.escape(label(item.minutes))}'
                     f"<b>{html.escape(item.outcome)}</b></div>")
    st.html(f'{STYLE}<div class="fp-strip" role="group" aria-label="Tested offsets">{"".join(cells)}</div>')


def show_card(record: Record, store: Store) -> None:
    result = record.result
    with st.container(border=True):
        st.subheader(result.verdict.value, anchor=False)
        st.write(MEANING[result.verdict])
        if result.needs_human_check:
            st.warning("Needs human check. The AI wrote this test, so a maintainer must approve it.")
        if result.verdict is Verdict.NEED_INFO and result.facts and result.facts.missing:
            st.caption("Still missing")
            st.text("\n".join(result.facts.missing))
        if result.verdict is Verdict.SWITCH_FOUND:
            show_switch(result)
        for note in result.notes:
            st.text(note)
        show_untested_and_sources(result)
        if result.flips:
            show_actions(record, store)


def show_switch(result: Result) -> None:
    point = result.flip_point
    switch, start, fix = st.columns(3)
    switch.caption("Switch")
    switch.text(str(result.flips.switch))
    if point:
        start.caption("Flip point")
        start.text(label(point.fails_at) if point.fails_at is not None else point.note)
    if result.workaround:
        fix.caption("Workaround")
        fix.code(result.workaround.setting, language=None)
        fix.text("Passed 3 of 3 on the reporter's setup" if result.workaround.works else "Does not work")
    if point:
        show_offsets(result)
        st.caption("The flip point holds for the time fixed in the test. It moves at other times of day.")
        places = expected_places(point)
        if places:
            st.caption(f"Expected to be affected, not tested: {', '.join(places)}.")
        if result.workaround and result.workaround.setting.startswith("TZ="):
            st.caption("Changing TZ affects every time the app shows.")
    if result.location:
        st.caption("Where to look: suspected, not proven")
        st.code(f"{result.location.file}, line {result.location.line}\n{result.location.text.strip()}", language=None)
        st.text(result.location.reason)


def show_untested_and_sources(result: Result) -> None:
    untested = [str(d) for d in result.flips.untested] if result.flips else []
    if untested:
        with st.expander(f"Not tested ({len(untested)})"):
            st.text("\n".join(untested))
    linked = [s for s in result.suspects if s.link]
    if linked:
        with st.expander(f"Sources ({len(linked)})", expanded=True):
            for suspect in linked:
                st.text(f"{suspect.difference}\n{suspect.reason}")
                st.link_button("Open source", suspect.link)


def show_actions(record: Record, store: Store) -> None:
    st.caption("Run the proof again")
    st.code(rerun_command(Path(record.folder)), language="powershell", wrap_lines=True)
    if record.result.approved:
        st.success("Test approved by a maintainer.")
    elif st.button("Approve test", type="primary", key=f"approve-{record.id}",
                   help="You confirm that the failure is the reported one and the expected value is right."):
        with st.status("Saving approval", expanded=True):
            approve(record, store, tell=st.text)
        st.rerun()


def open_record(number: int | None) -> None:
    """Keep the open result in the address, so a refresh does not lose it."""
    if number is None:
        st.query_params.pop("record", None)
    else:
        st.query_params["record"] = str(number)


def main() -> None:
    load_dotenv(ROOT / ".env")
    st.set_page_config(page_title="FlipPoint", layout="centered")
    store = Store()
    st.title("FlipPoint", anchor=False)
    st.write("Find the setting that turns a bug on, and prove it.")

    st.header("1. Report", anchor=False)
    ready = report_input()
    st.caption("The issue, the report without its setup, the project's source files and the package changes go to "
               "the AI service. Package names, versions and the symptom go to Tavily.")
    if st.button("Investigate", type="primary", disabled=ready is None):
        open_record(run(*ready, store))

    past = store.recent()
    if past:
        with st.expander("Past investigations"):
            chosen = st.selectbox(
                "Investigation", past, index=None, placeholder="Choose one", key="past",
                format_func=lambda r: f"#{r.id} {r.result.issue.splitlines()[0][:60]}: {r.result.verdict.value}")
            if st.button("Open", disabled=chosen is None):
                open_record(chosen.id)

    number = st.query_params.get("record", "")
    record = store.get(int(number)) if number.isdecimal() and len(number) < 10 else None
    if record is None:
        return
    st.caption(f"Showing investigation #{record.id}")
    st.text(record.result.issue.splitlines()[0])
    st.header("2. Test", anchor=False)
    show_test(record.result)
    st.header("3. Flips", anchor=False)
    show_flips(record.result)
    st.header("4. Proof card", anchor=False)
    show_card(record, store)


if __name__ == "__main__":
    main()

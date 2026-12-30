"""Investigate one case.

python flippoint.py demo/invoice/case.json
python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
"""

import argparse
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from ai import AI, AIError
from cache import Cache
from flip_point import check_workaround, expected_places, find_flip_point, label
from flips import find_switch, list_differences, summarize
from gate import check_code, check_runs, check_sides, crash_in
from groups import find_pair
from location import where_to_look
from models import Attempt, Case, IssueFacts, Pair, Report, Result, Run, Verdict
from project import find_quote, read_files
from research import Research
from runner import Runner
from store import Record, Store
from verdict import decide, without_a_test

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
MAX_ATTEMPTS = 3
Tell = Callable[[str], None]
# These errors come from the setup, so a new test would not help.
SETUP_ERRORS = {"BuildError", "BuildTimeout", "DockerError", "ContainerError", "BadTimezone"}


@dataclass
class TestSearch:
    """The outcome of asking the AI for a test."""

    __test__ = False

    path: Path
    accepted: bool = False
    confirmed: bool = False
    state: str = ""
    attempts: list[Attempt] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def judge(runner: Runner, code: str, quote: str | None, files: dict[str, str],
          report: Report) -> tuple[str, str]:
    """Put one test through the whole proof gate."""
    runner.crash = crash_in(report.output)
    reason = check_code(code, quote, files)
    if not reason and not runner.crash:
        reason = check_sides(code)
    if reason:
        return "rejected", reason
    runs = runner.repeat(report.setup, 3)
    if any(run.error_type in SETUP_ERRORS for run in runs if run.outcome == "ERROR"):
        return "setup", "The reporter's setup could not be rebuilt."
    return check_runs(runs, report)


def find_test(case: Case, project: Path, path: Path, facts: IssueFacts, files: dict[str, str],
              ai: AI, make_runner=Runner, tell: Tell = lambda text: None) -> TestSearch:
    """Ask for a test, up to three times, until the proof gate accepts one."""
    search = TestSearch(path)
    code = reason = ""
    for number in range(1, MAX_ATTEMPTS + 1):
        written = (ai.rewrite_test(facts, case.report, files, code, reason) if number > 1
                   else ai.write_test(facts, case.report, files))
        code = written.code
        tell(f"Test {number} written. Putting it through the proof gate")
        path.write_text(code, encoding="utf-8", newline="\n")
        search.state, reason = judge(make_runner(project, path), code, written.source_quote,
                                     files, case.report)
        search.accepted = search.state in ("accepted", "unconfirmed")
        search.attempts.append(Attempt(number=number, code=code, accepted=search.accepted,
                                       reason=reason, source_quote=written.source_quote))
        tell(f"Test {number} {'accepted' if search.accepted else 'rejected'}. {reason}")
        if search.accepted:
            sourced = find_quote(written.source_quote, files) == "documentation"
            search.confirmed = search.state == "accepted" and sourced
            if search.state == "unconfirmed":
                search.notes.append("The reporter must confirm that this failure is the one they saw.")
            if not sourced:
                search.notes.append("The expected value has no source in the documentation, "
                                    "so the maintainer must approve the test.")
            break
        if search.state in ("setup", "flaky"):
            break
    return search


def investigate(case: Case, folder: Path, output: Path, ai: AI | None = None,
                research: Research | None = None, make_runner=Runner,
                tell: Tell = lambda text: None) -> Result:
    """Run the whole investigation. `folder` holds the case file."""
    project = folder / case.project
    files = read_files(project)
    differences = list_differences(case.working, case.reporter)
    result = Result(issue=case.issue, verdict=Verdict.NEED_INFO)
    symptom = case.issue

    if case.test:
        test, confirmed = folder / case.test, case.test_confirmed
    else:
        if ai is None:
            raise AIError("This case has no test, so it needs the AI")
        output.mkdir(parents=True, exist_ok=True)
        tell("Reading the issue")
        result.facts = ai.read_issue(case.issue, case.report)
        symptom = result.facts.symptom
        search = find_test(case, project, output / "test_issue.py", result.facts, files, ai,
                           make_runner, tell)
        result.attempts, result.notes = search.attempts, search.notes
        if not search.accepted:
            result.verdict = without_a_test(search.state)
            return result
        test, confirmed = search.path, search.confirmed or case.test_confirmed

    runner = make_runner(project, test)
    runner.crash = crash_in(case.report.output)
    suspects = differences
    if ai and research:
        tell("Ranking the differences")
        result.suspects, notes = research.rank(differences, symptom, files, ai)
        result.notes += notes
        suspects = [suspect.difference for suspect in result.suspects]
    flips = result.flips = find_switch(runner, case.working, case.reporter, suspects, tell)
    if decide(flips, True) is Verdict.SWITCH_NOT_FOUND:
        find_pair(runner, case.working, case.reporter, suspects, flips, tell)
    result.test_confirmed = confirmed
    result.verdict = decide(flips, confirmed)
    # An AI-written test that fails everywhere may simply be wrong.
    result.needs_human_check = (result.verdict is Verdict.FAILS_EVERYWHERE
                                and not case.test_confirmed)
    if result.verdict is Verdict.SWITCH_FOUND:
        # With two separate causes, no offset alone can stop the bug, so there is no boundary to find.
        separate = flips.pair is not None and flips.pair.kind == "either"
        zone = next((cause for cause in flips.causes if cause.kind == "timezone"), None)
        if zone and not separate:
            result.flip_point = find_flip_point(
                runner, case.reporter, zone, flips.reporter_runs[0], tell)
        # When both causes are needed, undoing one is enough. A timezone change affects the whole app,
        # so it is the last choice.
        fixes = ([flips.causes] if separate else
                 [[cause] for cause in sorted(flips.causes, key=lambda c: c.kind == "timezone")])
        for fix in fixes:
            result.workaround = check_workaround(runner, case.reporter, *fix)
            if result.workaround.works:
                break
        tell(f"Workaround {result.workaround.setting}: "
             f"{'works' if result.workaround.works else 'does not work'}")
        result.location = where_to_look(case.report, flips.cause_text, flips.reporter_runs[0].message, files, ai)
    return result


def save(case: Case, folder: Path, output: Path, result: Result, store: Store) -> int:
    """Save the result, and a case file that repeats the same proof without the AI."""
    output.mkdir(parents=True, exist_ok=True)
    (output / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    test = output / "test_issue.py"
    if case.test and (folder / case.test).resolve() != test.resolve():
        shutil.copyfile(folder / case.test, test)
    has_test = result.flips is not None
    final = case.model_copy(update={
        "project": str((folder / case.project).resolve()),
        "test": str(test.resolve()) if has_test else None, "test_confirmed": result.test_confirmed})
    if has_test:
        (output / "case.json").write_text(final.model_dump_json(indent=2), encoding="utf-8")
    return store.add(final, result, output)


def rerun_command(output: Path) -> str:
    return f'python flippoint.py "{output / "case.json"}"'


def approve(record: Record, store: Store, make_runner=Runner, tell: Tell = lambda text: None,
            ai: AI | None = None) -> Result:
    """The maintainer accepts the test and its expected value."""
    case = record.case.model_copy(update={"test_confirmed": True})
    old = record.result
    if old.verdict is Verdict.NEED_INFO:
        # The switch may already be proven, but the flip point and workaround were never tested.
        new = investigate(case, Path(record.folder), Path(record.folder), ai, make_runner=make_runner, tell=tell)
        result = new.model_copy(update={
            "facts": old.facts, "attempts": old.attempts, "suspects": old.suspects})
    else:
        result = old.model_copy(update={"test_confirmed": True, "needs_human_check": False})
    result.approved = True
    store.update(record.id, case, result)
    folder = Path(record.folder)
    (folder / "case.json").write_text(case.model_dump_json(indent=2), encoding="utf-8")
    (folder / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result


def retest(record: Record, code: str, output: Path, store: Store, make_runner=Runner,
           tell: Tell = lambda text: None, ai: AI | None = None) -> tuple[int | None, str]:
    """Put a maintainer's edited test through the gate, then prove it again.

    Saving an edited test also approves it. Returns the new record's number, or None and the reason.
    """
    project = Path(record.case.project)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "test_issue.py"
    path.write_text(code, encoding="utf-8", newline="\n")
    tell("Putting your test through the proof gate")
    state, reason = judge(make_runner(project, path), code, None, read_files(project), record.case.report)
    if state not in ("accepted", "unconfirmed"):
        return None, reason
    tell(f"Test accepted. {reason}")
    case = record.case.model_copy(update={"test": str(path.resolve()), "test_confirmed": True})
    old = record.result
    attempt = Attempt(number=len(old.attempts) + 1, code=code, accepted=True,
                      reason=f"Edited by a maintainer. {reason}")
    result = investigate(case, output, output, ai, make_runner=make_runner, tell=tell).model_copy(update={
        "facts": old.facts, "suspects": old.suspects, "attempts": [*old.attempts, attempt], "approved": True})
    return save(case, output, output, result, store), ""


def first_line(runs: list[Run]) -> str:
    return next((f" ({run.message.splitlines()[0]})" for run in runs if run.message), "")


def show(result: Result) -> None:
    print(f"Issue:      {result.issue}")
    if result.facts:
        print(f"Symptom:    {result.facts.symptom}")
    for attempt in result.attempts:
        print(f"Test {attempt.number}:     {'ACCEPTED' if attempt.accepted else 'REJECTED'}. {attempt.reason}")
        if attempt.accepted:
            print(f"Source:     \"{attempt.source_quote}\"")
    if any(s.difference.kind == "package" and s.reason for s in result.suspects):
        print("\nSuspects in test order")
        for number, suspect in enumerate(result.suspects, 1):
            print(f"  {number:>2}. {suspect.difference}\n      {suspect.reason}")
            if suspect.link:
                print(f"      {suspect.link}")
    if result.flips:
        show_flips(result)

    human = " (needs human check)" if result.needs_human_check else ""
    print(f"\nVerdict:    {result.verdict.value}{human}")
    if result.verdict is Verdict.NEED_INFO and result.facts and result.facts.missing:
        print(f"Missing:    {'; '.join(result.facts.missing)}")
    if result.verdict is Verdict.SWITCH_FOUND:
        show_switch(result)
    for note in result.notes:
        print(f"Note:       {note}")


def show_flips(result: Result) -> None:
    flips = result.flips
    print()
    for name, runs in [("Working", flips.working_runs), ("Reporter", flips.reporter_runs)]:
        print(f"{name + ' setup:':<16} {summarize(runs)} in {len(runs)} runs{first_line(runs)}")
    if flips.flips:
        print("\nDifferences tested")
    for flip in flips.flips:
        print(f"  {flip.status:<14} {flip.difference}")
        if flip.status == "switch":
            print(f"    added to the working setup:        {summarize(flip.added)} {len(flip.added)} of 3")
            print(f"    removed from the reporter's setup: {summarize(flip.removed)} {len(flip.removed)} of 3")
        elif flip.note:
            print(f"    {flip.note.splitlines()[-1]}")
    if flips.pair:
        show_pair(flips.pair)
    elif flips.pair_note:
        print(f"\nTwo causes: {flips.pair_note}")
    if flips.untested:
        print(f"  not tested     {', '.join(d.name for d in flips.untested)}")


def show_pair(pair: Pair) -> None:
    print("\nTwo causes" + (", both needed" if pair.kind == "together" else ", either one is enough"))
    print(f"  A = {pair.first}\n  B = {pair.second}")
    for row in pair.table:
        on = lambda value: "on " if value else "off"
        print(f"    A {on(row.first_on)}  B {on(row.second_on)}  {summarize(row.runs)} {len(row.runs)} of 3")
    print(f"    both removed from the reporter's setup: {summarize(pair.removed)} {len(pair.removed)} of 3")


def show_switch(result: Result) -> None:
    print(f"Switch:     {result.flips.cause_text}")
    point = result.flip_point
    if point and point.fails_at is not None:
        print(f"Flip point: {label(point.fails_at)} (passes at {label(point.passes_at)})")
        print("            Valid for the input and time in this test. With others, the boundary can move.")
        places = expected_places(point)
        if places:
            print(f"            Expected to be affected, not tested: {', '.join(places)}")
    elif point:
        print(f"Flip point: {point.note}")
    if point:
        print("Offsets:    " + ", ".join(f"{label(t.minutes)} {t.outcome}" for t in point.tested))
    if result.workaround:
        state = "passes 3 of 3 on the reporter's setup" if result.workaround.works else "DOES NOT WORK"
        print(f"Workaround: {result.workaround.setting} ({state})")
        if result.workaround.setting.startswith("TZ="):
            print("            This changes every time the app shows.")
    if result.location:
        print(f"Look at:    {result.location.file}, line {result.location.line}: {result.location.text.strip()}")
        print(f"            Suspected, not proven. {result.location.reason}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Find the switch that causes a bug.")
    parser.add_argument("case", type=Path, help="path to a case file")
    parser.add_argument("--check-test", type=Path, metavar="FILE",
                        help="only put this test through the proof gate")
    options = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # Search results may hold characters Windows cannot print.
    load_dotenv(ROOT / ".env")
    path = options.case.resolve()
    case = Case.model_validate_json(path.read_text(encoding="utf-8"))

    if options.check_test:
        project = path.parent / case.project
        code = options.check_test.read_text(encoding="utf-8")
        state, reason = judge(Runner(project, options.check_test), code, None,
                              read_files(project), case.report)
        print(f"{'ACCEPTED' if state == 'accepted' else 'NOT ACCEPTED'}: {reason}")
        return 0 if state == "accepted" else 1

    cache = Cache()
    output = RESULTS / f"{path.parent.name}-{path.stem}"
    print("Investigating. New container images can take a minute to build.\n", flush=True)
    try:
        ai = None if case.test else AI(cache)
        result = investigate(case, path.parent, output, ai, Research(cache))
    except AIError as error:
        print(f"Stopped, no verdict: {error}")
        return 1
    show(result)
    save(case, path.parent, output, result, Store())
    if result.flips:
        print(f"\nRun the proof again:\n  {rerun_command(output)}")
    print(f"\n{cache.calls} new AI and search requests. Saved to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

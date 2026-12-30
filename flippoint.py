"""Investigate one case.

python flippoint.py demo/invoice/case.json
python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from ai import AI, AIError
from cache import Cache
from flip_point import check_workaround, expected_places, find_flip_point, label
from flips import find_switch, list_differences, summarize
from gate import check_code, check_runs
from models import Attempt, Case, IssueFacts, Report, Result, Run, Verdict
from project import find_quote, read_files
from research import Research
from runner import Runner
from verdict import decide, without_a_test

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
MAX_ATTEMPTS = 3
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
    reason = check_code(code, quote, files)
    if reason:
        return "rejected", reason
    runs = runner.repeat(report.setup, 3)
    if any(run.error_type in SETUP_ERRORS for run in runs if run.outcome == "ERROR"):
        return "setup", "The reporter's setup could not be rebuilt."
    return check_runs(runs, report)


def find_test(case: Case, project: Path, path: Path, facts: IssueFacts, files: dict[str, str],
              ai: AI, make_runner=Runner) -> TestSearch:
    """Ask for a test, up to three times, until the proof gate accepts one."""
    search = TestSearch(path)
    code = reason = ""
    for number in range(1, MAX_ATTEMPTS + 1):
        written = (ai.rewrite_test(facts, case.report, files, code, reason) if number > 1
                   else ai.write_test(facts, case.report, files))
        code = written.code
        path.write_text(code, encoding="utf-8", newline="\n")
        search.state, reason = judge(make_runner(project, path), code, written.source_quote,
                                     files, case.report)
        search.accepted = search.state in ("accepted", "unconfirmed")
        search.attempts.append(Attempt(number=number, code=code, accepted=search.accepted,
                                       reason=reason, source_quote=written.source_quote))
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
                research: Research | None = None, make_runner=Runner) -> Result:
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
        result.facts = ai.read_issue(case.issue, case.report)
        symptom = result.facts.symptom
        search = find_test(case, project, output / "test_issue.py", result.facts, files, ai, make_runner)
        result.attempts, result.notes = search.attempts, search.notes
        if not search.accepted:
            result.verdict = without_a_test(search.state)
            return result
        test, confirmed = search.path, search.confirmed or case.test_confirmed

    runner = make_runner(project, test)
    suspects = differences
    if ai and research:
        result.suspects, notes = research.rank(differences, symptom, files, ai)
        result.notes += notes
        suspects = [suspect.difference for suspect in result.suspects]
    flips = result.flips = find_switch(runner, case.working, case.reporter, suspects)
    result.verdict = decide(flips, confirmed)
    # An AI-written test that fails everywhere may simply be wrong.
    result.needs_human_check = (result.verdict is Verdict.FAILS_EVERYWHERE
                                and not case.test_confirmed)
    if result.verdict is Verdict.SWITCH_FOUND:
        if flips.switch.kind == "timezone":
            result.flip_point = find_flip_point(
                runner, case.reporter, flips.switch, flips.reporter_runs[0])
        result.workaround = check_workaround(runner, case.reporter, flips.switch)
    return result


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
    if flips.untested:
        print(f"  not tested     {', '.join(d.name for d in flips.untested)}")


def show_switch(result: Result) -> None:
    print(f"Switch:     {result.flips.switch}")
    point = result.flip_point
    if point and point.fails_at is not None:
        print(f"Flip point: {label(point.fails_at)} (passes at {label(point.passes_at)})")
        print("            Valid for the time fixed in the test. At other times the boundary moves.")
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
    output.mkdir(parents=True, exist_ok=True)
    (output / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print(f"\n{cache.calls} new AI and search requests. Saved to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

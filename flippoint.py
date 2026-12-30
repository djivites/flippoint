"""Investigate one case: python flippoint.py demo/invoice/case.json"""

import argparse
import sys
from pathlib import Path

from flip_point import check_workaround, expected_places, find_flip_point, label
from flips import find_switch, summarize
from models import Case, Result, Verdict
from runner import Runner
from verdict import decide

RESULTS = Path(__file__).resolve().parent / "results"


def investigate(case: Case, runner: Runner) -> Result:
    flips = find_switch(runner, case.working, case.reporter)
    result = Result(issue=case.issue, verdict=decide(flips, case.test_confirmed), flips=flips)
    if result.verdict is Verdict.SWITCH_FOUND:
        if flips.switch.kind == "timezone":
            result.flip_point = find_flip_point(
                runner, case.reporter, flips.switch, flips.reporter_runs[0])
        result.workaround = check_workaround(runner, case.reporter, flips.switch)
    return result


def show(result: Result) -> None:
    flips = result.flips
    print(f"Issue:      {result.issue}")
    for name, runs in [("Working", flips.working_runs), ("Reporter", flips.reporter_runs)]:
        detail = next((f" ({run.message.splitlines()[0]})" for run in runs if run.message), "")
        print(f"{name + ' setup:':<16} {summarize(runs)} in {len(runs)} runs{detail}")
    print("\nDifferences tested")
    for flip in flips.flips:
        print(f"  {flip.status:<14} {flip.difference}")
        if flip.status == "switch":
            print(f"    added to the working setup:       {summarize(flip.added)} {len(flip.added)} of 3")
            print(f"    removed from the reporter's setup: {summarize(flip.removed)} {len(flip.removed)} of 3")
        elif flip.note:
            print(f"    {flip.note.splitlines()[-1]}")
    for difference in flips.untested:
        print(f"  {'not tested':<14} {difference}")

    print(f"\nVerdict:    {result.verdict.value}")
    if flips.switch:
        print(f"Switch:     {flips.switch}")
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
    parser.add_argument("case", type=Path, help="path to a case.json file")
    path = parser.parse_args().case.resolve()
    case = Case.model_validate_json(path.read_text(encoding="utf-8"))
    print("Running tests in containers. The first run also builds images.\n", flush=True)
    result = investigate(case, Runner(path.parent / case.project, path.parent / case.test))
    show(result)
    RESULTS.mkdir(exist_ok=True)
    saved = RESULTS / f"{path.parent.name}.json"
    saved.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nSaved to {saved}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

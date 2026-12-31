"""The terminal version. Start it with flippoint.py."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from backend.from_github import Draft, LinkError, draft_from_link
from backend.investigation import investigate, judge, rerun_command, save
from backend.models import Case, Pair, Result, Run, Verdict
from backend.paths import RESULTS, ROOT
from backend.proof.flip_point import expected_places, label
from backend.proof.flips import summarize
from backend.proof.runner import Runner
from backend.services.ai import AI, AIError
from backend.services.github_issue import IssueError
from backend.services.research import Research
from backend.storage.cache import Cache
from backend.storage.project import read_files
from backend.storage.store import Store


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


def show_draft(draft: Draft) -> bool:
    """Show what the link gave, and ask whether it is the reported bug."""
    print(f"\n{draft.title}\n\n{draft.code}")
    for fact in draft.facts:
        print(f"  {fact.label:<20} {fact.value:<12} {fact.source}")
    print(f"\nPackages of {draft.reporter_date}: {draft.reporter_printed}")
    print(f"Packages of {draft.working_date}: {draft.working_printed}")
    if not draft.seen_in_issue:
        print("The first result is not written in the issue. Check that it is the same bug.")
    try:
        return input("\nIs this the bug from the issue? [y/n] ").strip().lower().startswith("y")
    except EOFError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Find the switch that causes a bug.")
    parser.add_argument("case", help="a GitHub issue link, or the path to a case file")
    parser.add_argument("--check-test", type=Path, metavar="FILE",
                        help="only put this test through the proof gate")
    options = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # Search results may hold characters Windows cannot print.
    load_dotenv(ROOT / ".env")
    if options.case.startswith("https://"):
        return from_link(options.case)
    path = Path(options.case).resolve()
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
    return finish(case, path.parent, output, result, cache)


def from_link(link: str) -> int:
    cache, output = Cache(), RESULTS / f"link-{datetime.now():%Y%m%d-%H%M%S}"
    tell = lambda text: print(text, flush=True)
    try:
        ai = AI(cache)
        draft = draft_from_link(link, output, ai, tell)
        if not show_draft(draft):
            print("Stopped, no verdict.")
            return 1
        case = draft.case.model_copy(update={"test_confirmed": True})
        result = investigate(case, ROOT, output, ai, Research(cache), tell=tell)
    except (AIError, IssueError, LinkError) as error:
        print(f"Stopped, no verdict: {error}")
        return 1
    print()
    return finish(case, ROOT, output, result, cache)


def finish(case: Case, folder: Path, output: Path, result: Result, cache: Cache) -> int:
    show(result)
    save(case, folder, output, result, Store())
    if result.flips:
        print(f"\nRun the proof again:\n  {rerun_command(output)}")
    print(f"\n{cache.calls} new AI and search requests. Saved to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

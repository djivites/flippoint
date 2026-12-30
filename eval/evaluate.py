"""Score FlipPoint on the planted cases and the real issues.

python eval/evaluate.py --check          check the cases themselves with hand-written tests, no AI
python eval/evaluate.py --only tz-day    run chosen cases with the AI
python eval/evaluate.py                  run every case with the AI, and print the report

Finished cases are kept for each model, so a stopped run continues where it was.
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

from dotenv import load_dotenv
from pydantic import BaseModel

import planted
import real
from backend.services.ai import AI, AIError
from backend.storage.cache import Cache
from backend.investigation import investigate
from backend.proof.flips import find_switch, list_differences
from backend.proof.gate import crash_in
from backend.models import Case, FlipResult, Report, Result, Setup, Verdict
from backend.storage.project import read_files
from backend.services.research import Research
from backend.proof.runner import Runner

FOLDER = ROOT / "results" / "eval"
KINDS = ["one cause", "two causes", "fails everywhere", "no bug", "real issue"]
CASES = [*planted.CASES, *real.CASES]
ALONE = """Decide what causes this bug, only by reading. Nothing can be run.
verdict must be exactly one of the verdicts in the data. Use "Switch found" only if one or two of the
listed differences between the setups cause the bug, and name them in causes, exactly as given.
Otherwise leave causes empty."""


class Opinion(BaseModel):
    verdict: str
    causes: list[str] = []


def prepare(item: planted.Planted, folder: Path, hand: bool = False) -> Case:
    """Write the project to disk. The answer never goes into the folder the AI reads."""
    project = folder / "app"
    project.mkdir(parents=True, exist_ok=True)
    for name, text in item.files.items():
        (project / name).write_text(text, encoding="utf-8", newline="\n")
    if hand:
        (folder / "test_hand.py").write_text(item.hand_test + "\n", encoding="utf-8", newline="\n")

    def setup(side: int) -> Setup:
        return Setup(python=item.python[side], tz=item.tz[side],
                     packages={name: versions[side] for name, versions in item.packages.items()})

    return Case(issue=item.issue, project="app", working=setup(0), test="test_hand.py" if hand else None,
                test_confirmed=hand,
                report=Report(command=item.command, expected=item.expected, actual=item.actual, output=item.output,
                              captured_at=item.captured_at, os="Linux", setup=setup(1)))


def is_right(item: planted.Planted, verdict: str, causes: list[str]) -> bool:
    return verdict in item.verdicts and (verdict != planted.FOUND or set(causes) == item.causes)


def flip_runs(flips: FlipResult) -> int:
    """Container runs spent on single differences: one to try each, six more to prove one."""
    return sum(7 if flip.removed else 1 for flip in flips.flips)


def names(result: Result) -> list[str]:
    return [cause.name for cause in result.flips.causes] if result.flips else []


def check_one(item: planted.Planted) -> tuple[str, bool, str]:
    folder = FOLDER / "check" / item.id
    result = investigate(prepare(item, folder, hand=True), folder, folder)
    # The hand-written test says what is right, so a case without a bug passes everywhere.
    good = is_right(item, result.verdict.value, names(result))
    works = result.workaround is None or result.workaround.works
    return item.id, good and works, f"{result.verdict.value} {names(result)}"


def run_one(item: planted.Planted, folder: Path) -> dict:
    cache, started = Cache(), time.monotonic()
    ai = AI(cache)
    case = prepare(item, folder)
    result = investigate(case, folder, folder, ai, Research(cache, hidden=item.link))
    seconds = round(time.monotonic() - started)
    (folder / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")

    differences = list_differences(case.working, case.reporter)
    opinion = ai.ask(ALONE, {
        "issue": case.issue, "report": case.report.model_dump(), "working_setup": case.working.model_dump(),
        "differences": [d.name for d in differences], "files": read_files(folder / "app"),
        "verdicts": [verdict.value for verdict in Verdict]}, Opinion)

    answer = {
        "id": item.id, "kind": item.kind, "expected": [list(item.verdicts), sorted(item.causes)],
        "verdict": result.verdict.value, "causes": sorted(names(result)),
        "right": is_right(item, result.verdict.value, names(result)),
        "attempts": len(result.attempts), "seconds": seconds,
        "alone_verdict": opinion.verdict, "alone_causes": sorted(opinion.causes),
        "alone_right": is_right(item, opinion.verdict, opinion.causes), "new_requests": cache.calls,
    }
    if result.flips and result.flips.switch and result.flips.switch.kind == "package":
        # Repeat the search in the plain order, to see what the ranking saved.
        runner = Runner(folder / "app", folder / "test_issue.py")
        runner.crash = crash_in(case.report.output)
        plain = find_switch(runner, case.working, case.reporter, differences)
        answer |= {"runs_ranked": flip_runs(result.flips), "runs_unranked": flip_runs(plain)}
    return answer


def report(rows: list[dict], failed: list[str], model: str) -> str:
    done = {row["id"] for row in rows}
    lines = [f"Model: {model}", f"Cases finished: {len(rows)} of {len(CASES)}", "",
             "| Case type | FlipPoint correct | AI alone correct |", "|---|---|---|"]
    for kind in KINDS:
        group = [row for row in rows if row["kind"] == kind]
        if group:
            lines.append(f"| {kind.capitalize()} | {sum(r['right'] for r in group)} of {len(group)} "
                         f"| {sum(r['alone_right'] for r in group)} of {len(group)} |")
    lines.append(f"| **All** | {sum(r['right'] for r in rows)} of {len(rows)} "
                 f"| {sum(r['alone_right'] for r in rows)} of {len(rows)} |")

    def false_switches(verdict: str, causes: str) -> int:
        return sum(r[verdict] == planted.FOUND and (planted.FOUND not in r["expected"][0]
                                                   or r[causes] != r["expected"][1]) for r in rows)

    lines += ["", f"False \"Switch found\" verdicts: FlipPoint {false_switches('verdict', 'causes')}, "
                  f"AI alone {false_switches('alone_verdict', 'alone_causes')}"]
    ranked = [r for r in rows if "runs_ranked" in r]
    if ranked:
        lines.append(f"Test runs to find a package switch, over {len(ranked)} cases: "
                     f"{sum(r['runs_ranked'] for r in ranked)} with Tavily ranking, "
                     f"{sum(r['runs_unranked'] for r in ranked)} without")
    attempts = Counter(r["attempts"] for r in rows)
    lines.append("Attempts per case: " + ", ".join(f"{n} used {k}" for k, n in sorted(attempts.items())))
    wrong = [r for r in rows if not r["right"]]
    if wrong:
        lines += ["", "Wrong answers:"]
        lines += [f"- {r['id']}: {r['verdict']} {r['causes'] or ''}, expected {' or '.join(r['expected'][0])} "
                  f"{r['expected'][1] or ''}" for r in wrong]
    if failed:
        lines += ["", "Stopped by an error, not scored:", *(f"- {text}" for text in failed)]
    missing = [item.id for item in CASES if item.id not in done]
    if missing and len(missing) < len(CASES):
        lines += ["", f"Not run: {', '.join(missing)}"]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score FlipPoint.")
    parser.add_argument("--check", action="store_true", help="check the cases with hand-written tests, no AI")
    parser.add_argument("--only", nargs="+", metavar="ID", help="run only these cases")
    parser.add_argument("--fresh", action="store_true", help="run finished cases again")
    parser.add_argument("--jobs", type=int, default=0, help="cases at the same time")
    options = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    unknown = set(options.only or []) - {item.id for item in CASES}
    if unknown:
        parser.error(f"unknown cases: {', '.join(sorted(unknown))}")
    chosen = [item for item in CASES if not options.only or item.id in options.only]

    if options.check:
        with ThreadPoolExecutor(options.jobs or 3) as pool:
            results = []
            for number, good, text in pool.map(check_one, chosen):
                print(f"{'ok   ' if good else 'WRONG'} {number:<18} {text}", flush=True)
                results.append(good)
        print(f"{sum(results)} of {len(results)} cases behave as planted")
        return 0 if all(results) else 1

    load_dotenv(ROOT / ".env")
    model = os.environ.get("AI_MODEL", "")
    folder = FOLDER / re.sub(r"[^\w.-]+", "_", model or "no-model")

    def work(item: planted.Planted) -> dict | str:
        saved = folder / item.id / "score.json"
        if saved.is_file() and not options.fresh:
            return json.loads(saved.read_text(encoding="utf-8"))
        try:
            row = run_one(item, folder / item.id)
        except AIError as error:
            return f"{item.id}: {str(error)[:200]}"
        saved.write_text(json.dumps(row, indent=2), encoding="utf-8")
        return row

    failed = []
    # Few at a time, because AI services limit requests per minute.
    with ThreadPoolExecutor(options.jobs or 2) as pool:
        for row in pool.map(work, chosen):
            if isinstance(row, str):
                failed.append(row)
                print(f"ERROR {row}", flush=True)
            else:
                print(f"{'right' if row['right'] else 'WRONG'} {row['id']:<18} {row['verdict']} {row['causes'] or ''} "
                      f"({row['seconds']}s, {row['new_requests']} new requests)", flush=True)
    rows = [json.loads(path.read_text(encoding="utf-8")) for item in CASES
            if (path := folder / item.id / "score.json").is_file()]
    text = report(rows, failed, model)
    (folder / "report.md").write_text(text + "\n", encoding="utf-8")
    print(f"\n{text}\n\nSaved to {folder / 'report.md'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

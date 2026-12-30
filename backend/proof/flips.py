"""Find the one difference that turns the bug on and off, and prove it both ways."""

import re
from collections.abc import Callable
from typing import Protocol

from backend.models import Difference, Flip, FlipResult, Run, Setup, Summary


class RunsTests(Protocol):
    def repeat(self, setup: Setup, times: int = 3) -> list[Run]: ...


def summarize(runs: list[Run]) -> Summary:
    outcomes = {run.outcome for run in runs}
    if not outcomes or "ERROR" in outcomes:
        return "ERROR"
    return outcomes.pop() if len(outcomes) == 1 else "FLAKY"


def without_places(text: str) -> str:
    """Remove what differs between machines: install paths after import errors, and memory addresses."""
    text = re.sub(r" \((?:/|~|[A-Za-z]:[\\/])[^()]*\)", "", text)
    return re.sub(r"0x[0-9a-fA-F]+", "0x", text)


def same_failure(runs: list[Run], reference: Run) -> bool:
    """True if every run failed in the same way as the reporter's setup."""

    def signature(run: Run) -> tuple[str, str, str]:
        return run.outcome, run.error_type, without_places(run.message)

    return bool(runs) and all(signature(run) == signature(reference) for run in runs)


def list_differences(working: Setup, reporter: Setup) -> list[Difference]:
    found = []
    if working.python != reporter.python:
        found.append(Difference(kind="python", name="Python",
                                working=working.python, reporter=reporter.python))
    for name in sorted(working.packages.keys() | reporter.packages.keys()):
        old, new = working.packages.get(name), reporter.packages.get(name)
        if old != new:
            found.append(Difference(kind="package", name=name, working=old, reporter=new))
    if working.tz != reporter.tz:
        found.append(Difference(kind="timezone", name="timezone",
                                working=working.tz, reporter=reporter.tz))
    return found


def with_value(setup: Setup, difference: Difference, value: str | None) -> Setup:
    """Copy a setup with one thing changed. None removes a package."""
    if difference.kind == "package":
        packages = {k: v for k, v in setup.packages.items() if k != difference.name}
        if value is not None:
            packages[difference.name] = value
        return setup.model_copy(update={"packages": packages})
    field = "python" if difference.kind == "python" else "tz"
    return setup.model_copy(update={field: value})


def try_difference(runner: RunsTests, working: Setup, reporter: Setup,
                    difference: Difference, reference: Run) -> Flip:
    added_setup = with_value(working, difference, difference.reporter)
    first = runner.repeat(added_setup, 1)
    if summarize(first) == "ERROR":
        return Flip(difference=difference, status="could not test",
                    note=first[0].message, added=first)
    if summarize(first) == "PASS":
        return Flip(difference=difference, status="no effect", added=first)

    # The first failure was only a hint, so the proof uses three new runs.
    added = runner.repeat(added_setup, 3)
    removed = runner.repeat(with_value(reporter, difference, difference.working), 3)
    turns_on = same_failure(added, reference)
    turns_off = summarize(removed) == "PASS"
    if turns_on and turns_off:
        status, note = "switch", ""
    elif turns_on or turns_off:
        status = "partial"
        note = ("Adding it causes the bug, but removing it does not cleanly fix it."
                if turns_on else
                "Removing it fixes the bug, but adding it does not cleanly cause the same failure.")
    else:
        status, note = "partial", "It failed once, but neither direction could be proven."
    return Flip(difference=difference, status=status, note=note, added=added, removed=removed)


def find_switch(runner: RunsTests, working: Setup, reporter: Setup,
                suspects: list[Difference] | None = None,
                tell: Callable[[str], None] = lambda text: None) -> FlipResult:
    """Test suspects in order and stop at the first proven switch."""
    suspects = list_differences(working, reporter) if suspects is None else suspects
    tell("Running the test on both setups, 3 times each")
    result = FlipResult(working_runs=runner.repeat(working, 3),
                        reporter_runs=runner.repeat(reporter, 3))
    tell(f"Working setup: {summarize(result.working_runs)}. "
         f"Reporter's setup: {summarize(result.reporter_runs)}")
    reference = result.reporter_runs[0]
    ready = (summarize(result.working_runs) == "PASS"
             and same_failure(result.reporter_runs, reference)
             and reference.outcome == "FAIL")
    if ready:
        for difference in suspects:
            tell(f"Testing {difference}")
            flip = try_difference(runner, working, reporter, difference, reference)
            result.flips.append(flip)
            tell(f"{difference}: {flip.status}")
            if flip.status == "switch":
                break
    result.untested = suspects[len(result.flips):]
    return result

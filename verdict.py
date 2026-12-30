"""Decide the verdict with plain code. The AI never does."""

from flips import summarize
from models import FlipResult, Verdict


def decide(result: FlipResult, test_confirmed: bool) -> Verdict:
    """Apply the six checks in order."""
    working, reporter = summarize(result.working_runs), summarize(result.reporter_runs)
    if "ERROR" in (working, reporter):
        return Verdict.COULD_NOT_TEST
    if "FLAKY" in (working, reporter):
        return Verdict.FLAKY
    if reporter != "FAIL":
        return Verdict.NOT_REPRODUCED
    if not test_confirmed:
        return Verdict.NEED_INFO
    if working != "PASS":
        return Verdict.FAILS_EVERYWHERE
    if result.switch is None:
        return Verdict.SWITCH_NOT_FOUND
    return Verdict.SWITCH_FOUND

"""Decide the verdict with plain code. The AI never does."""

from backend.models import FlipResult, Verdict
from backend.proof.flips import summarize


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
    if not result.causes:
        return Verdict.SWITCH_NOT_FOUND
    return Verdict.SWITCH_FOUND


def without_a_test(last_state: str) -> Verdict:
    """The verdict when no attempt gave an acceptable test. `last_state` comes from the proof gate."""
    return {
        "setup": Verdict.COULD_NOT_TEST,
        "flaky": Verdict.FLAKY,
        "passed": Verdict.NOT_REPRODUCED,
    }.get(last_state, Verdict.NEED_INFO)

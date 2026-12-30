"""Fast tests of the decision code. A fake runner stands in for Docker."""

import pytest
from pydantic import ValidationError

from backend.models import Difference, Run, Setup, Verdict
from backend.proof.flip_point import (
    check_workaround,
    expected_places,
    find_flip_point,
    label,
    possible_offsets,
    tz_value,
)
from backend.proof.flips import find_switch, list_differences
from backend.proof.verdict import decide

PASS = Run(outcome="PASS")
FAIL = Run(outcome="FAIL", error_type="AssertionError", message="assert 2027 == 2026")
OTHER = Run(outcome="FAIL", error_type="ValueError", message="ValueError: no")
ERROR = Run(outcome="ERROR", message="no wheel")

WORKING = Setup(python="3.12", packages={"a": "1", "b": "1"}, tz="UTC")
REPORTER = Setup(python="3.13", packages={"a": "2", "b": "2"}, tz="Asia/Kolkata")
TIMEZONE = Difference(kind="timezone", name="timezone", working="UTC", reporter="Asia/Kolkata")


class Fake:
    def __init__(self, rule):
        self.rule, self.count = rule, 0

    def repeat(self, setup, times=3):
        runs = []
        for _ in range(times):
            self.count += 1
            answer = self.rule(setup)
            runs.append(answer if isinstance(answer, Run) else FAIL if answer else PASS)
        return runs


def solve(rule, confirmed=True):
    result = find_switch(Fake(rule), WORKING, REPORTER)
    return result, decide(result, confirmed)


@pytest.mark.parametrize("rule, name", [
    (lambda s: s.python == "3.13", "Python"),
    (lambda s: s.packages["b"] == "2", "b"),
    (lambda s: s.tz != "UTC", "timezone"),
])
def test_finds_each_kind_of_switch(rule, name):
    result, verdict = solve(rule)
    assert verdict is Verdict.SWITCH_FOUND
    assert result.switch.name == name


def test_two_causes_are_not_a_switch():
    _, verdict = solve(lambda s: s.python == "3.13" and s.tz != "UTC")
    assert verdict is Verdict.SWITCH_NOT_FOUND


def test_either_cause_is_only_partial():
    result, verdict = solve(lambda s: s.python == "3.13" or s.tz != "UTC")
    assert verdict is Verdict.SWITCH_NOT_FOUND
    assert [f.status for f in result.flips] == ["partial", "no effect", "no effect", "partial"]


def test_a_different_failure_is_not_proof():
    def rule(s):
        if s == REPORTER:
            return FAIL
        return OTHER if s.python == "3.13" else PASS
    result, verdict = solve(rule)
    assert verdict is Verdict.SWITCH_NOT_FOUND
    assert result.flips[0].status == "partial"


def test_uninstallable_mix_is_skipped():
    def rule(s):
        if s.python == "3.13" and s.packages["a"] == "1":
            return ERROR
        return s.tz != "UTC"
    result, verdict = solve(rule)
    assert result.flips[0].status == "could not test"
    assert verdict is Verdict.SWITCH_FOUND


@pytest.mark.parametrize("rule, confirmed, expected", [
    (lambda s: ERROR if s == REPORTER else PASS, True, Verdict.COULD_NOT_TEST),
    (lambda s: False, True, Verdict.NOT_REPRODUCED),
    (lambda s: s == REPORTER, False, Verdict.NEED_INFO),
    (lambda s: True, True, Verdict.FAILS_EVERYWHERE),
])
def test_other_verdicts(rule, confirmed, expected):
    assert solve(rule, confirmed)[1] is expected


def test_flaky():
    answers = iter([False, False, False, True, False, True])
    assert solve(lambda s: next(answers))[1] is Verdict.FLAKY


def test_differences_ignore_package_spelling():
    old = Setup(python="3.12", packages={"Typing_Extensions": "4"})
    new = Setup(python="3.12", packages={"typing-extensions": "4", "x": "1"})
    assert [str(d) for d in list_differences(old, new)] == ["x: not installed -> 1"]


@pytest.mark.parametrize("minutes, value, text", [
    (240, "<+04>-4", "UTC+4:00"), (210, "<+0330>-3:30", "UTC+3:30"),
    (-300, "<-05>5", "UTC-5:00"), (0, "<+00>-0", "UTC+0:00"), (-30, "<-0030>0:30", "UTC-0:30"),
])
def test_offset_format(minutes, value, text):
    assert tz_value(minutes) == value
    assert label(minutes) == text
    assert possible_offsets(value) == [minutes]


def offset(setup):
    return possible_offsets(setup.tz)[0]


@pytest.mark.parametrize("start", [30, 60, 240, 300, 330])
def test_flip_point(start):
    point = find_flip_point(Fake(lambda s: offset(s) >= start), REPORTER, TIMEZONE, FAIL)
    assert (point.passes_at, point.fails_at) == (start - 30, start)


def test_flip_point_when_the_failing_side_is_west():
    west = TIMEZONE.model_copy(update={"reporter": "America/Bogota"})
    point = find_flip_point(Fake(lambda s: offset(s) <= -120), REPORTER, west, FAIL)
    assert (point.passes_at, point.fails_at) == (-90, -120)
    assert "Phoenix" in expected_places(point)


def test_no_boundary_when_the_bug_comes_and_goes():
    point = find_flip_point(Fake(lambda s: 240 <= offset(s) < 800), REPORTER, TIMEZONE, FAIL)
    assert point.fails_at is None and "more than once" in point.note


def test_no_boundary_after_an_error():
    rule = lambda s: ERROR if 0 < offset(s) < 330 else offset(s) >= 240
    point = find_flip_point(Fake(rule), REPORTER, TIMEZONE, FAIL)
    assert point.fails_at is None and "ERROR" in point.note


def test_workaround_uses_the_known_good_value():
    result = check_workaround(Fake(lambda s: s.tz != "UTC"), REPORTER, TIMEZONE)
    assert result.setting == "TZ=UTC" and result.works and len(result.runs) == 3


@pytest.mark.parametrize("bad", [
    {"python": "3.12\nRUN x"}, {"python": "3.12", "packages": {"a b": "1"}},
    {"python": "3.12", "packages": {"a": "1 --index-url x"}}, {"python": "3.12", "tz": "$(x)"},
])
def test_setup_rejects_unsafe_text(bad):
    with pytest.raises(ValidationError):
        Setup(**bad)

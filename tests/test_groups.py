"""Fast tests of the search for two causes."""

from itertools import combinations

import pytest
from test_flips import ERROR, FAIL, OTHER, PASS, Fake

from backend.investigation import investigate
from backend.models import Case, Report, Setup, Verdict
from backend.proof.flips import find_switch, list_differences
from backend.proof.groups import find_pair, shrink
from backend.proof.verdict import decide

NAMES = "abcdef"
WORKING = Setup(python="3.12", packages=dict.fromkeys(NAMES, "1"), tz="UTC")
REPORTER = Setup(python="3.13", packages=dict.fromkeys(NAMES, "2"), tz="Asia/Kolkata")


def new(setup, name):
    return {"Python": setup.python == "3.13", "timezone": setup.tz != "UTC"}.get(
        name, setup.packages.get(name) == "2")


def solve(rule):
    fake = Fake(rule)
    suspects = list_differences(WORKING, REPORTER)
    result = find_switch(fake, WORKING, REPORTER, suspects)
    if decide(result, True) is Verdict.SWITCH_NOT_FOUND:
        find_pair(fake, WORKING, REPORTER, suspects, result)
    return result, decide(result, True)


ALL = ["Python", *NAMES, "timezone"]


@pytest.mark.parametrize("kind, join", [("together", all), ("either", any)])
@pytest.mark.parametrize("pair", list(combinations(ALL, 2)), ids="-".join)
def test_every_pair_is_found(pair, kind, join):
    result, verdict = solve(lambda s: join(new(s, name) for name in pair))
    assert verdict is Verdict.SWITCH_FOUND
    assert {result.pair.first.name, result.pair.second.name} == set(pair)
    assert result.pair.kind == kind
    outcomes = [row.runs[0].outcome for row in result.pair.table]
    assert outcomes == (["PASS", "PASS", "PASS", "FAIL"] if kind == "together" else ["PASS"] + ["FAIL"] * 3)
    assert all(len(row.runs) == 3 for row in result.pair.table) and len(result.pair.removed) == 3


@pytest.mark.parametrize("join", [all, any])
def test_three_causes_are_not_claimed(join):
    result, verdict = solve(lambda s: join(new(s, name) for name in ("a", "d", "timezone")))
    assert verdict is Verdict.SWITCH_NOT_FOUND
    assert result.pair is None and "3 differences" in result.pair_note


def test_a_pair_plus_another_cause_is_not_claimed():
    _, verdict = solve(lambda s: new(s, "a") and new(s, "b") or new(s, "e") and new(s, "f"))
    assert verdict is Verdict.SWITCH_NOT_FOUND


def test_a_different_failure_does_not_count():
    def rule(s):
        if s == REPORTER:
            return FAIL
        return OTHER if new(s, "a") and new(s, "b") else PASS
    assert solve(rule)[1] is Verdict.SWITCH_NOT_FOUND


def test_groups_that_cannot_be_installed_are_skipped():
    def rule(s):
        if new(s, "c") and not new(s, "d"):
            return ERROR
        return new(s, "a") and new(s, "timezone")
    result, verdict = solve(rule)
    assert verdict is Verdict.SWITCH_FOUND
    assert {result.pair.first.name, result.pair.second.name} == {"a", "timezone"}


def test_a_single_switch_never_starts_the_group_search():
    result, verdict = solve(lambda s: new(s, "b"))
    assert verdict is Verdict.SWITCH_FOUND and result.pair is None


@pytest.mark.parametrize("target", [{0}, {3}, {0, 7}, {2, 3}, {1, 4, 6}, set(range(8))])
def test_shrink_finds_the_smallest_group(target):
    assert set(shrink(8, lambda groups: [target <= set(g) for g in groups])) == target


@pytest.mark.parametrize("rule, setting, boundary", [
    (lambda s: new(s, "a") and s.tz != "UTC" and not s.tz.startswith("<-") and s.tz != "<+00>-0", "a==1", 30),
    (lambda s: new(s, "a") or s.tz == "Asia/Kolkata", "a==1 and TZ=UTC", None),
])
def test_workaround_for_a_pair(tmp_path, rule, setting, boundary):
    (tmp_path / "app").mkdir()
    (tmp_path / "test_a.py").write_text("")
    case = Case(issue="x", project="app", test="test_a.py", test_confirmed=True, working=WORKING,
                report=Report(setup=REPORTER))
    result = investigate(case, tmp_path, tmp_path, make_runner=lambda project, test: Fake(rule))
    assert result.verdict is Verdict.SWITCH_FOUND
    assert result.workaround.setting == setting and result.workaround.works
    assert (result.flip_point.fails_at if result.flip_point else None) == boundary

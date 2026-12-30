"""Fast tests of the capture script, GitHub links, storage, location and the page."""

import ast
import json
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app
import flippoint
import flippoint_capture as capture
import github_issue
from flippoint import approve, investigate, save
from location import from_traceback, verified, where_to_look
from models import (Case, Difference, FlipResult, Flip, Location, Report, Result, Run, Setup, Verdict,
                    Workaround)
from store import Store

ROOT = Path(__file__).parent.parent
PASS, FAIL = Run(outcome="PASS"), Run(outcome="FAIL", error_type="AssertionError", message="assert 2027 == 2026")


# Capture script

@pytest.mark.parametrize("text, gone", [
    ("API_KEY=abc123", "abc123"), ('"password": "hunter2"', "hunter2"), ("--token s3cret", "s3cret"),
    ("Authorization: Bearer abcdefgh12345", "abcdefgh12345"), ("postgres://me:pw@host/db", "me:pw"),
    ("gsk_" + "a1" * 20, "a1a1"), ("tvly-" + "b2" * 20, "b2b2"), ("sam@example.com", "sam@"),
    ("eyJhbGciOi.eyJzdWIi.c2ln", "eyJzdWIi"), ("x " + "Ab3" * 15, "Ab3Ab3"),
    (r"C:\Users\Sam\app\a.py", "Sam"), ("c:/users/sam/app/a.py", "sam"), ("hello Sam!", "Sam"),
])
def test_private_text_is_removed(text, gone):
    assert gone not in capture.clean(text, home=r"C:\Users\Sam", user="Sam")


@pytest.mark.parametrize("text", ["2027", "16777217.0", "assert total == 5", "sample output", "TypeError: bad token"])
def test_normal_text_is_kept(text):
    assert capture.clean(text, home="/home/sam", user="sam") == text


def answers(*values):
    left = list(values)

    def ask(prompt):
        if not left:
            raise EOFError
        return left.pop(0)
    return ask


COMMAND = ["--", "python", "-c", "print('one'); print(2027); raise SystemExit(3)"]


def test_nothing_is_saved_without_a_yes(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for replies in (("2026", "", "no"), ("2026", "", ""), ("2026",)):
        assert capture.main(COMMAND, answers(*replies)) == 1
    assert list(tmp_path.iterdir()) == []
    assert "Nothing was saved" in capsys.readouterr().out


def test_everything_saved_was_shown_first(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert capture.main(COMMAND, answers("2026", "", "yes")) == 0
    saved = (tmp_path / "flippoint-report.json").read_text(encoding="utf-8")
    shown = capsys.readouterr().out
    assert saved.strip() in shown and "AI service" in shown
    report = Report.model_validate_json(saved)
    assert (report.expected, report.actual, report.exit_code) == ("2026", "2027", 3)
    assert report.output == "one\n2027"
    assert report.setup.packages["pytest"] and "pip" not in report.setup.packages
    assert report.captured_at[-6] in "+-"


def test_capture_uses_only_the_standard_library():
    tree = ast.parse((ROOT / "flippoint_capture.py").read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert {n.split(".")[0] for n in names} <= sys.stdlib_module_names


@pytest.mark.parametrize("seconds, value", [(19800, "<+0530>-5:30"), (-18000, "<-05>5"), (0, "<+00>-0")])
def test_offset_fallback(seconds, value):
    assert capture.offset_zone(seconds) == value


def test_old_timezone_names_are_updated(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Calcutta")
    assert capture.find_timezone() == "Asia/Kolkata"


# GitHub links

@pytest.mark.parametrize("link", ["https://github.com/a/b.c/issues/12", "github.com/a/b.c/issues/12#issuecomment-1"])
def test_issue_links(link):
    assert github_issue.api_url(link) == "https://api.github.com/repos/a/b.c/issues/12"


@pytest.mark.parametrize("link", ["https://evil.com/a/b/issues/1", "https://github.com/a/b/pull/1",
                                  "https://github.com.evil.com/a/b/issues/1", "file:///etc/passwd", ""])
def test_other_links_are_refused(link):
    with pytest.raises(github_issue.IssueError):
        github_issue.api_url(link)


# Where to look

FILES = {"invoice.py": "import x\n\ndef year():\n    return now().year\n", "README.md": "# Invoice\n"}
SWITCH = Difference(kind="timezone", name="timezone", working="UTC", reporter="Asia/Kolkata")


def place(**changes):
    return Location(**{"file": "invoice.py", "line": 4, "text": "return now().year", "reason": "r", **changes})


def test_only_real_lines_are_shown():
    assert verified(place(), FILES)
    for wrong in ({"line": 3}, {"line": 99}, {"line": 0}, {"text": "return 1"}, {"file": "other.py"},
                  {"file": "README.md", "line": 1, "text": "# Invoice"}):
        assert verified(place(**wrong), FILES) is None


def test_crash_location_is_the_last_project_line():
    output = ('Traceback (most recent call last):\n  File "/home/me/app/invoice.py", line 4, in year\n'
              '    return now().year\n  File "/x/site-packages/lib/invoice.py", line 1, in f\n    boom()\nValueError: no')
    assert from_traceback(output, FILES).line == 4
    assert where_to_look(Report(setup=Setup(python="3.12"), output=output), SWITCH, "", FILES, None).line == 4


# Storage and approval

def example(verdict=Verdict.SWITCH_FOUND, **changes):
    flips = FlipResult(working_runs=[PASS] * 3, reporter_runs=[FAIL] * 3,
                       flips=[Flip(difference=SWITCH, status="switch", added=[FAIL] * 3, removed=[PASS] * 3)])
    return Result(issue="Dates <b>wrong</b>", verdict=verdict, flips=flips,
                  workaround=Workaround(setting="TZ=UTC", works=True, runs=[PASS] * 3), **changes)


def demo_case(**changes):
    text = (ROOT / "demo" / "invoice" / "case_hand_test.json").read_text(encoding="utf-8")
    return Case.model_validate_json(text).model_copy(update=changes)


class FakeRunner:
    def __init__(self, project, test):
        assert Path(project).is_dir() and Path(test).is_file()

    def repeat(self, setup, times=3):
        return [FAIL if setup.tz == "Asia/Kolkata" else PASS] * times


def test_saved_case_repeats_the_proof_from_anywhere(tmp_path):
    store = Store(tmp_path / "a.db")
    folder = ROOT / "demo" / "invoice"
    number = save(demo_case(), folder, tmp_path / "out", example(test_confirmed=True), store)
    again = Case.model_validate_json((tmp_path / "out" / "case.json").read_text(encoding="utf-8"))
    result = investigate(again, tmp_path, tmp_path / "x", make_runner=FakeRunner)
    assert result.verdict is Verdict.SWITCH_FOUND
    assert store.get(number).case == again and store.recent()[0].id == number and store.get(99) is None


def test_approval_completes_an_unconfirmed_result(tmp_path):
    store = Store(tmp_path / "a.db")
    folder = ROOT / "demo" / "invoice"
    case = demo_case(test_confirmed=False)
    first = investigate(case, folder, tmp_path / "out", make_runner=FakeRunner)
    assert first.verdict is Verdict.NEED_INFO and first.workaround is None
    number = save(case, folder, tmp_path / "out", first, store)
    approve(store.get(number), store, FakeRunner)
    after = store.get(number)
    assert after.result.approved and after.result.verdict is Verdict.SWITCH_FOUND
    assert after.result.workaround.works and after.case.test_confirmed


def test_approval_clears_the_human_check(tmp_path):
    store = Store(tmp_path / "a.db")
    number = save(demo_case(), ROOT / "demo" / "invoice", tmp_path / "out",
                  example(Verdict.FAILS_EVERYWHERE, needs_human_check=True), store)
    result = approve(store.get(number), store, FakeRunner)
    assert result.verdict is Verdict.FAILS_EVERYWHERE and not result.needs_human_check


# Page

@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setattr("store.Store.__init__.__defaults__", (tmp_path / "page.db",))
    monkeypatch.setattr(flippoint, "RESULTS", tmp_path)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)


def test_page_opens(page):
    page.run()
    assert not page.exception
    assert page.title[0].value == "FlipPoint"


@pytest.mark.parametrize("verdict", list(Verdict))
def test_every_verdict_has_a_card(page, tmp_path, verdict):
    number = save(demo_case(), ROOT / "demo" / "invoice", tmp_path / "out", example(verdict), Store())
    page.query_params["record"] = str(number)
    page.run()
    assert not page.exception
    assert verdict.value in [item.value for item in page.subheader]
    assert any("flippoint.py" in block.value for block in page.code)


def test_approve_button(page, tmp_path):
    number = save(demo_case(), ROOT / "demo" / "invoice", tmp_path / "out", example(), Store())
    page.query_params["record"] = str(number)
    page.run()
    page.button(key=f"approve-{number}").click().run()
    assert not page.exception
    assert Store().get(number).result.approved
    assert any("approved" in item.value for item in page.success)


def test_own_bug_needs_every_input(page):
    page.run()
    page.segmented_control(key="source").set_value(app.OWN).run()
    assert not page.exception
    assert next(b for b in page.button if b.label == "Investigate").disabled


def test_package_text():
    assert app.packages_from_text("numpy==1.26.4\n\n# note\nsix == 1.16.0") == {"numpy": "1.26.4", "six": "1.16.0"}
    with pytest.raises(ValueError):
        app.packages_from_text("numpy>=1")

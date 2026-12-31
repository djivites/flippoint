"""Reading a GitHub link. The AI, GitHub, the package index and containers are replaced, except in the last tests."""

import io
import json
import runpy
from datetime import datetime, timezone

import pytest

from backend import from_github as link
from backend.from_github import Found, LinkError, Package, Printed, draft_from_link
from backend.models import Run, Setup
from backend.proof.runner import Runner, dockerfile
from backend.services import packages
from backend.services.github_issue import Issue, IssueError, fetch_issue

BODY = """Works in shapes 1.4, broken in v2.0.0 on Python 3.11:
```python
import shapes
print(shapes.area(2))
```
It prints `ValueError: no area`"""
FOUND = Found(code="import shapes\nprint(shapes.area(2))", python="3.11", packages=[Package(name="shapes", version="v2.0.0")])


def issue(body=BODY, created="2024-03-01T00:00:00Z"):
    return lambda _: Issue("Area is broken", body, created, "https://github.com/a/shapes/issues/7", "a/shapes issue 7")


class FakeAI:
    def __init__(self, found=FOUND):
        self.found = found

    def ask(self, task, data, shape):
        return self.found


class PrintingRunner:
    """Fails with shapes 2.0.0 and works with everything else."""

    works = {"1.4": "4"}

    def __init__(self, project, test):
        self.test = test

    def printed(self, setup):
        version = setup.packages["shapes"]
        if version in self.works:
            return json.dumps([self.works[version], ""])
        return json.dumps(["ValueError: no area", "Traceback (most recent call last):\nValueError: no area"])


@pytest.fixture(autouse=True)
def index(monkeypatch):
    """shapes 1.4 came out in 2020, 2.0.0 in 2024 and 2.1.0 later that year."""
    def packages_on(wanted, python, moment):
        newest = "1.4" if moment.year < 2024 else "2.0.0" if moment < datetime(2024, 6, 1, tzinfo=timezone.utc) else "2.1.0"
        if wanted["shapes"] == "2.0.0" and newest == "1.4":
            raise packages.PackageError("not yet")
        return {"shapes": wanted["shapes"] or newest}
    monkeypatch.setattr(link, "packages_on", packages_on)
    monkeypatch.setattr(packages, "packages_on", packages_on)


def read(tmp_path, found=FOUND, body=BODY, runner=PrintingRunner, told=None):
    return draft_from_link("https://github.com/a/shapes/issues/7", tmp_path, FakeAI(found),
                           (told if told is not None else []).append, issue(body), runner)


def test_a_link_fills_in_the_whole_case(tmp_path):
    draft = read(tmp_path)
    case = draft.case
    assert case.reporter == Setup(python="3.11", packages={"shapes": "2.0.0"})
    assert case.working == Setup(python="3.11", packages={"shapes": "1.4"})
    assert (draft.reporter_printed, draft.working_printed, draft.seen_in_issue) == ("ValueError: no area", "4", True)
    assert draft.working_date == "3 September 2023" and case.link == "https://github.com/a/shapes/issues/7"
    assert {f.label: f.source for f in draft.facts} == {"Code": "in the issue", "Python": "in the issue", "shapes": "in the issue"}
    assert case.test_confirmed is False, "only a person can say that this is the reported bug"


def test_the_test_file_only_runs_the_issues_code(tmp_path, monkeypatch):
    draft = read(tmp_path)
    assert (tmp_path / "app" / "issue_code.py").read_text() == "import shapes\nprint(shapes.area(2))\n"
    monkeypatch.chdir(tmp_path / "app")
    (tmp_path / "app" / "shapes.py").write_text("def area(x):\n    return x * x\n")
    names = runpy.run_path(draft.case.test)
    names["test_code_from_the_issue"]()
    (tmp_path / "app" / "shapes.py").write_text("def area(x):\n    raise ValueError('no area')\n")
    assert names["run_the_code"]()[0] == "ValueError: no area"
    with pytest.raises(AssertionError):
        names["test_code_from_the_issue"]()


def test_a_later_fix_is_used_when_the_bug_was_always_there(tmp_path):
    class FixedLater(PrintingRunner):
        works = {"2.1.0": "4"}
    told = []
    draft = read(tmp_path, runner=FixedLater, told=told)
    assert draft.case.working.packages == {"shapes": "2.1.0"} and draft.working_date == "29 June 2024"
    assert "The bug is there too" in told and any(t.startswith("Going forward to 29 June 2024") for t in told)


def test_no_difference_is_said_plainly(tmp_path):
    class NeverWorks(PrintingRunner):
        works = {}
    with pytest.raises(LinkError, match="no working setup was found. It printed: ValueError: no area"):
        read(tmp_path, runner=NeverWorks)


def test_a_setup_that_cannot_be_built_is_said_plainly(tmp_path):
    class Broken(PrintingRunner):
        def printed(self, setup):
            return Run(outcome="ERROR", error_type="BuildError", message="no wheel")
    with pytest.raises(LinkError, match="could not be rebuilt. no wheel"):
        read(tmp_path, runner=Broken)


@pytest.mark.parametrize("code, message", [
    ("", "no Python code"),
    ("import shapes\nshapes.delete_everything()", "not in the issue, so nothing was run"),
    ("print(shapes.area(2))\nimport shapes, os", "not in the issue"),
])
def test_code_the_issue_does_not_contain_is_never_run(tmp_path, code, message):
    with pytest.raises(LinkError, match=message):
        read(tmp_path, FOUND.model_copy(update={"code": code}))
    assert not (tmp_path / "app").exists()


@pytest.mark.parametrize("body, code, message", [
    ("def broken(:", "def broken(:", "not complete Python"),
    ("def test_x(capsys):\n    pass", "def test_x(capsys):\n    pass", "extra parts"),
])
def test_code_that_cannot_run_alone(tmp_path, body, code, message):
    with pytest.raises(LinkError, match=message):
        read(tmp_path, Found(code=code), body)


def test_invented_versions_are_dropped():
    found = [Package(name="shapes", version="2.0.0"), Package(name="numpy", version="1.0"), Package(name="Shapes", version="9.9")]
    assert link.checked_packages(found[:2], BODY) == {"shapes": "2.0.0"}
    assert link.checked_packages(found[2:], BODY) == {"shapes": ""}
    assert not link.written("3.1", "Python 3.11") and not link.written("2.0", "2.0.0") and link.written("2.0.0", "is 2.0.0.")


@pytest.mark.parametrize("version, year, expected", [
    ("3.11.5", 2023, "3.11"), ("3.7", 2020, "3.8"), ("", 2023, "3.11"), ("", 2019, "3.8"), ("3.12", 2023, "3.11")])
def test_the_python_version(version, year, expected):
    text = "I use Python 3.11.5 and 3.7 here"  # 3.12 is not written, so it is not believed.
    assert link.choose_python(version, text, datetime(year, 10, 1, tzinfo=timezone.utc))[0] == expected


def test_a_package_name_cannot_become_an_option():
    for name, version in (("--index-url", ""), ("a @ https://evil.example/a.whl", ""), ("a", "1 --index-url x")):
        with pytest.raises(ValueError):
            packages.requirement(name, version)


def test_a_pull_request_is_not_an_issue(monkeypatch):
    from backend.services import github_issue
    reply = io.BytesIO(b'{"title": "x", "pull_request": {}}')
    monkeypatch.setattr(github_issue.urllib.request, "urlopen", lambda *a, **k: reply)
    with pytest.raises(IssueError, match="pull request"):
        fetch_issue("https://github.com/a/b/issues/1")


def test_an_older_python_gets_test_tools_that_support_it():
    assert "time-machine==2.19.0" in dockerfile(Setup(python="3.10")) and "pytest==8.4.2" in dockerfile(Setup(python="3.10.4"))
    assert "time-machine==3.6.0" in dockerfile(Setup(python="3.11"))


def test_a_result_line():
    assert link.last_line(Printed(text="a\nb")) == "b" and link.last_line(Printed(text="")) == "nothing, and there was no error"


@pytest.mark.docker
@pytest.mark.parametrize("python", ["3.8", "3.10"])
def test_the_issues_code_runs_in_a_container(tmp_path, python):
    project, test = tmp_path / "app", tmp_path / "test_issue.py"
    project.mkdir()
    (project / link.CODE).write_text("import sys\nprint(sys.version_info[:2])\nraise ValueError('é\\nsecond line')\n", encoding="utf-8")
    test.write_text(link.TEST.format(name="x", expected="''", code=link.CODE), encoding="utf-8")
    runner = Runner(project, test)
    shown = link.run_code(runner, Setup(python=python))
    assert shown.text.splitlines() == [f"(3, {python[2:]})", "ValueError: é"] and shown.crashed
    assert runner.run(Setup(python=python)).outcome == "FAIL"

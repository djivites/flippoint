"""One planted case per verdict, run in real containers."""

import pytest

from backend.investigation import investigate
from backend.models import Case, Report, Setup, Verdict
from backend.proof.runner import Runner

pytestmark = pytest.mark.docker

GOOD = Setup(python="3.12", packages={"packaging": "24.2"}, tz="UTC")
BAD = Setup(python="3.13", packages={"packaging": "25.0"}, tz="Asia/Kolkata")
MISSING = BAD.model_copy(update={"packages": {"packaging": "0.0.999"}})
NEW_PYTHON = "sys.version_info >= (3, 13)"
NEW_PACKAGE = "version('packaging') == '25.0'"
INDIA = "time.timezone == -19800"


class ChangingRunner(Runner):
    """Changes the project before each run, which makes the test flaky in a predictable way."""

    count = 0

    def repeat(self, setup, times=3):
        runs = []
        for _ in range(times):
            self.count += 1
            (self.project / "app.py").write_text(f"def broken(): return {self.count % 2 == 0}")
            runs.append(self.run(setup))
        return runs


@pytest.mark.parametrize("bug, reporter, confirmed, runner, verdict", [
    ("True", MISSING, True, Runner, Verdict.COULD_NOT_TEST),
    ("False", BAD, True, ChangingRunner, Verdict.FLAKY),
    ("False", BAD, True, Runner, Verdict.NOT_REPRODUCED),
    (INDIA, BAD, False, Runner, Verdict.NEED_INFO),
    ("True", BAD, True, Runner, Verdict.FAILS_EVERYWHERE),
    (f"{NEW_PYTHON} and {NEW_PACKAGE} and {INDIA}", BAD, True, Runner, Verdict.SWITCH_NOT_FOUND),
    (NEW_PYTHON, BAD, True, Runner, Verdict.SWITCH_FOUND),
], ids=lambda value: value.name if isinstance(value, Verdict) else "")
def test_each_verdict(tmp_path, bug, reporter, confirmed, runner, verdict):
    project = tmp_path / "app"
    project.mkdir()
    (project / "app.py").write_text(f"import sys, time\nfrom importlib.metadata import version\ndef broken(): return {bug}\n")
    (tmp_path / "test_app.py").write_text(
        "from app import broken\ndef test_a(): assert broken() == False\n")
    case = Case(issue="x", project="app", test="test_app.py", test_confirmed=confirmed,
                working=GOOD, report=Report(setup=reporter))
    result = investigate(case, tmp_path, tmp_path / "out", make_runner=runner)
    assert result.verdict is verdict
    if verdict is Verdict.SWITCH_FOUND:
        assert result.flips.switch.name == "Python"

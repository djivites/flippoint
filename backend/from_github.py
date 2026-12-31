"""Turn a GitHub issue link into a case: its code, both setups, and what the code prints in each.

AI only finds things in the issue. Plain code checks that each one is really written there, and
containers decide whether the bug is real.
"""

import ast
import json
import re
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from backend.models import Case, Report, Run, Setup
from backend.proof.runner import Runner
from backend.services.ai import AI
from backend.services.github_issue import Issue, fetch_issue
from backend.services.packages import PackageError, packages_before, packages_on
from backend.services.research import IMPORT_NAMES
from backend.storage.project import imported

# The first day of each Python that the test tools support.
PYTHONS = {"3.8": "2019-10-14", "3.9": "2020-10-05", "3.10": "2021-10-04", "3.11": "2022-10-24", "3.12": "2023-10-02", "3.13": "2024-10-07", 
           "3.14": "2025-10-07"}
DAYS = (-180, -365, -730, 120, 365)  # First before the issue, when it may still have worked, then after a fix.
CODE = "issue_code.py"

FIND = """Find what is needed to run the bug in this GitHub issue. Copy everything exactly. Never invent or repair anything.
code: the complete Python code that shows the bug, as one file. If the issue writes the file line by line, such as in a
Dockerfile, join those lines. Leave it empty if the issue has no Python code that can run by itself.
python: the Python version of the setup with the bug.
packages: every Python package whose version in the setup with the bug is given, or that the code needs.
Leave version empty if it is not given. Leave out Python itself and the operating system.
works_with: package versions that the issue says do not have the bug, only if an exact version is given.
works_python: a Python version that the issue says does not have the bug.
timezone: the reporter's timezone as an IANA name, only if that name is in the issue."""

TEST = '''"""Made by FlipPoint from the code in {name}. No AI wrote this test."""

import json
import subprocess
import sys

EXPECTED = {expected}

RUN = """
import inspect, runpy, sys, traceback
try:
    names = runpy.run_path({code!r}, run_name="__main__")
    for name, thing in list(names.items()):
        if name.startswith("test_") and inspect.isfunction(thing):
            thing()
except SystemExit as stop:
    if stop.code not in (None, 0):
        print("Stopped with exit code", stop.code)
except BaseException as error:
    traceback.print_exc()
    text = str(error).strip().splitlines()
    print(type(error).__name__ + ": " + (text[0] if text else ""))
"""


def run_the_code():
    done = subprocess.run([sys.executable, "-W", "ignore", "-c", RUN], capture_output=True, text=True, timeout=45)
    return done.stdout.strip(), done.stderr.strip()


def test_code_from_the_issue():
    assert run_the_code()[0] == EXPECTED


if __name__ == "__main__":
    print(json.dumps(run_the_code()))
'''


class LinkError(Exception):
    """The issue cannot be turned into a case. The message is safe to show."""


class Package(BaseModel):
    name: str
    version: str = ""


class Found(BaseModel):
    code: str = ""
    python: str = ""
    packages: list[Package] = []
    works_with: list[Package] = []
    works_python: str = ""
    timezone: str = ""


class Fact(BaseModel):
    label: str
    value: str
    source: str  # "in the issue", or how it was worked out.


class Printed(BaseModel):
    text: str
    trace: str = ""

    @property
    def crashed(self) -> bool:
        return "Traceback (most recent call last)" in self.trace


class Draft(BaseModel):
    case: Case
    folder: str
    title: str
    name: str
    code: str
    facts: list[Fact]
    reporter_date: str
    working_date: str
    reporter_printed: str
    working_printed: str
    seen_in_issue: bool  # The error or value that appeared is also written in the issue.


def flat(text: str) -> str:
    return " ".join(text.split())


def same_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def written(value: str, text: str) -> bool:
    """The value is in the text by itself, so 3.0 is not found inside 13.0.1."""
    return bool(value) and re.search(rf"(?<![\w.]){re.escape(value)}(?!\w|\.\d)", text, re.IGNORECASE) is not None


def check_code(code: str, issue: str) -> str:
    """Every line must be in the issue, so the AI cannot change what is tested."""
    code = code.strip("\n")
    if not code.strip():
        raise LinkError("This issue has no Python code that can run by itself. Use My own bug, with the project's folder.")
    text = flat(issue)
    for line in code.splitlines():
        if line.strip() and flat(line) not in text:
            raise LinkError(f"The AI returned a line that is not in the issue, so nothing was run: {line.strip()[:120]}")
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as error:
        raise LinkError("The code in this issue is not complete Python, so it cannot run by itself.") from error
    if any(node.name.startswith("test_") and node.args.args for node in tree.body if isinstance(node, ast.FunctionDef)):
        raise LinkError("The code in this issue needs a test tool's extra parts, so it cannot run by itself.")
    return code + "\n"


def checked_packages(found: list[Package], issue: str) -> dict[str, str]:
    """Only names and versions that the issue really contains."""
    text, kept = same_name(issue), {}
    for package in found:
        name = same_name(package.name.strip())
        version = package.version.strip().lstrip("v=")
        if name in ("python", "") or not re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text):
            continue
        kept[name] = version if re.fullmatch(r"\d[\w.]*", version) and written(version, issue.replace("v" + version, version)) else ""
    return kept


def needed(code: str) -> list[str]:
    """Packages the code imports. Most have the same name as their module."""
    names = {module: package for package, module in IMPORT_NAMES.items()}
    return [same_name(names.get(module, module)) for module in sorted(imported({CODE: code}))
            if module not in sys.stdlib_module_names]


def choose_python(version: str, issue: str, created: datetime) -> tuple[str, str]:
    """The Python to use, and where it comes from."""
    match = re.match(r"3\.\d+", version)
    if match and written(version, issue):
        if match[0] in PYTHONS:
            return match[0], "in the issue"
        nearest = "3.8" if int(match[0][2:]) < 8 else max(PYTHONS, key=lambda v: int(v[2:]))
        return nearest, f"the issue says {match[0]}, which the test tools do not support"
    old = [v for v, first in PYTHONS.items() if datetime.fromisoformat(first + "T00:00:00+00:00") + timedelta(days=180) <= created]
    return (old or ["3.8"])[-1], "not in the issue, so a common version from that time"


def count_lines(code: str) -> str:
    count = len(code.strip().splitlines())
    return f"{count} line{'' if count == 1 else 's'}"


def day(moment: datetime) -> str:
    return f"{moment.day} {moment:%B %Y}"


def show(packages: dict[str, str]) -> str:
    return ", ".join(f"{name} {version}" for name, version in packages.items())


def run_code(runner: Runner, setup: Setup) -> Printed | Run:
    """What the issue's code prints in this setup."""
    done = runner.printed(setup)
    if isinstance(done, Run):
        return done
    text, trace = json.loads(done)
    return Printed(text=text, trace=trace)


def draft_from_link(link: str, folder: Path, ai: AI, tell: Callable[[str], None] = lambda text: None,
                    fetch: Callable[[str], Issue] = fetch_issue, make_runner=Runner) -> Draft:
    tell("Fetching the issue from GitHub")
    issue = fetch(link)
    created = datetime.fromisoformat(issue.created)
    tell(f"Read: {issue.title[:120]}")
    tell("AI is looking for the code and the versions")
    found = ai.ask(FIND, {"issue": issue.text}, Found)
    code = check_code(found.code, issue.text)
    tell("Checked: every line of the code is in the issue")

    python, python_source = choose_python(found.python.strip(), issue.text, created)
    stated = checked_packages(found.packages, issue.text)
    wanted = {**{name: "" for name in needed(code)}, **stated}
    good = {name: version for name, version in checked_packages(found.works_with, issue.text).items() if version}
    good_python = python
    if found.works_python and written(found.works_python, issue.text) and found.works_python[:4] in PYTHONS:
        good_python = found.works_python[:4]
    zone = found.timezone if written(found.timezone, issue.text) and known_zone(found.timezone) else "UTC"
    if not wanted and good_python == python and zone == "UTC":
        raise LinkError("The issue's code uses no packages and names no other setup, so there is nothing to compare.")

    project, test = folder / "app", folder / "test_issue.py"
    project.mkdir(parents=True, exist_ok=True)
    (project / CODE).write_text(code, encoding="utf-8", newline="\n")

    def write_test(expected: str) -> None:
        test.write_text(TEST.format(name=issue.name, expected=ascii(expected), code=CODE), encoding="utf-8", newline="\n")
    write_test("")

    tell(f"Finding the packages as they were on {day(created)}")
    try:
        reporter = Setup(python=python, tz=zone, packages=packages_on(wanted, python, created))
    except PackageError as error:
        raise LinkError(str(error)) from error
    runner = make_runner(project, test)
    tell(f"Running the issue's code with {show(reporter.packages)}")
    bad = run_code(runner, reporter)
    if isinstance(bad, Run):
        raise LinkError(f"The reporter's setup could not be rebuilt. {bad.message[-200:]}")
    tell(f"It printed: {last_line(bad)}")

    # Try other dates until the code behaves differently.
    moments = [created + timedelta(days=days) for days in DAYS]
    if good:
        moments.insert(3, created)
    moments = [moment for moment in moments if moment <= datetime.now(timezone.utc)]

    def look(moment: datetime) -> dict[str, str] | None:
        try:
            if moment < created:
                return packages_before({**wanted, **good}, good_python, moment)
            # After a fix, only packages that the issue's versions do not hold back can be newer.
            return packages_on({**({name: "" for name in wanted} if moment > created else wanted), **good},
                               good_python, moment)
        except PackageError:
            return None
    with ThreadPoolExecutor(3) as pool:
        others = list(pool.map(look, moments))
    tried = []
    for moment, packages in zip(moments, others):
        if packages is None or packages in tried or (packages == reporter.packages and good_python == python and zone == "UTC"):
            continue
        tried.append(packages)
        tell(f"{'Going back' if moment < created else 'Going forward' if moment > created else 'Staying'} "
             f"{'on' if moment == created else 'to'} {day(moment)}: {show(packages)}")
        working = Setup(python=good_python, tz="UTC", packages=packages)
        fine = run_code(runner, working)
        if isinstance(fine, Run) or fine.crashed or fine.text == bad.text:
            tell("That setup could not be built" if isinstance(fine, Run) else
                 "The bug is there too" if last_line(fine) == last_line(bad) else
                 f"It fails in another way there: {last_line(fine)}")
            continue
        tell(f"It behaves differently there. It printed: {last_line(fine)}")
        break
    else:
        raise LinkError("The code did not work with older or newer packages, so no working setup was found. "
                        f"It printed: {last_line(bad)}")

    write_test(fine.text)
    case = Case(issue=issue.title, link=issue.link, project=str(project.resolve()), test=str(test.resolve()),
                note=f"The code is copied from the issue. Both setups were rebuilt from the packages available on "
                     f"{day(created)} and {day(moment)}.",
                working=working, report=Report(
                    command=f"python {CODE}", expected=fine.text[:500] or "no error", actual="" if bad.crashed else bad.text[:500],
                    output=bad.trace if bad.crashed else bad.text, captured_at=issue.created.replace("Z", "+00:00"),
                    os="Linux", setup=reporter))
    facts = [Fact(label="Code", value=count_lines(code), source="in the issue"),
             Fact(label="Python", value=python, source=python_source)]
    facts += [Fact(label=name, value=version, source="in the issue" if stated.get(name) else f"newest on {day(created)}")
              for name, version in reporter.packages.items()]
    if zone != "UTC":
        facts.append(Fact(label="Timezone", value=zone, source="in the issue"))
    clue = last_line(bad)
    return Draft(case=case, folder=str(folder), title=issue.title, name=issue.name, code=code, facts=facts,
                 reporter_date=day(created), working_date=day(moment), reporter_printed=clue, working_printed=last_line(fine),
                 seen_in_issue=flat(clue)[:60] in flat(issue.text))


def known_zone(name: str) -> bool:
    try:
        return bool(ZoneInfo(name))
    except (ValueError, OSError, KeyError):
        return False


def last_line(printed: Printed) -> str:
    lines = printed.text.splitlines()
    return lines[-1][:300] if lines else "nothing, and there was no error"

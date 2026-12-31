"""The proof gate: reject tests that do not really show the reported bug."""

import ast
import re

from backend.models import Report, Run
from backend.proof.flips import summarize, without_places
from backend.storage.project import find_quote, modules

NETWORK = {"socket", "ssl", "urllib", "http", "requests", "httpx", "aiohttp", "urllib3", "ftplib",
           "smtplib", "websockets"}
PROGRAMS = {"subprocess", "multiprocessing", "pty", "ctypes", "importlib", "runpy"}
MOCKS = {"mock", "unittest"}
DANGEROUS_CALLS = {"eval", "exec", "compile", "__import__"}
OS_PROGRAMS = ("system", "popen", "exec", "spawn", "fork", "posix_spawn", "startfile", "_exit", "kill")
SKIPS = {"skip", "skipif", "xfail", "importorskip"}
# Fixtures that change the environment or replace code.
FIXTURES = {"monkeypatch", "mocker"}


def dotted(node: ast.AST) -> str:
    """Turn a.b.c into text. Anything else gives an empty string."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else ""


def check_code(code: str, quote: str | None, files: dict[str, str]) -> str:
    """Check a test before it runs. Return the reason to reject it, or an empty string."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as error:
        return f"The code is not valid Python: {error}"
    nodes = list(ast.walk(tree))
    tests = [n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name.startswith("test")]
    if len(tests) != 1:
        return f"Write exactly one test function, not {len(tests)}."
    test = tests[0]
    if isinstance(test, ast.AsyncFunctionDef):
        return "The test function must not be async, because pytest would not run it."

    checks = [n for n in ast.walk(test) if isinstance(n, ast.Assert)]
    if not checks:
        return "The test has no assertion."
    if all(not any(isinstance(n, (ast.Name, ast.Call)) for n in ast.walk(c.test)) for c in checks):
        return "The assertion compares only fixed values, so it checks nothing."

    ours, project_names = modules(files), set()
    for node in nodes:
        if isinstance(node, ast.Import):
            names = [alias.name.split(".")[0] for alias in node.names]
            project_names |= {(a.asname or a.name.split(".")[0]) for a in node.names
                              if a.name.split(".")[0] in ours}
        elif isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".")[0]]
            if names[0] in ours:
                project_names |= {alias.asname or alias.name for alias in node.names}
            if names[0] == "os":
                return "The test must not import names from os."
            if names[0] == "time" and any(alias.name == "tzset" for alias in node.names):
                return "The test changes the timezone."
            if names[0] == "pytest" and any(alias.name in SKIPS | {"mark"} for alias in node.names):
                return "The test may skip itself."
        else:
            continue
        for name in names:
            if name in ours:
                continue
            if name in NETWORK:
                return f"The test uses the network ({name})."
            if name in PROGRAMS:
                return f"The test can start other programs or load hidden code ({name})."
            if name in MOCKS:
                return "The test replaces code with mocks, so it may hide the bug."

    calls = [n for n in ast.walk(test) if isinstance(n, ast.Call)]
    if not any(dotted(c.func).split(".")[0] in project_names for c in calls):
        return "The test never calls the project's own code."

    for node in nodes:
        if isinstance(node, ast.Attribute):
            path = dotted(node)
            if node.attr in SKIPS and "pytest" in path:
                return "The test skips itself."
            if path.startswith("os.") and node.attr in {"environ", "environb", "putenv", "unsetenv", "getenv"}:
                return "The test uses environment variables."
            if path.startswith("os.") and node.attr.startswith(OS_PROGRAMS):
                return f"The test can start or stop programs ({path})."
            if node.attr == "tzset":
                return "The test changes the timezone."
        elif isinstance(node, ast.Constant) and node.value == "TZ":
            return "The test changes the timezone (TZ)."
        elif isinstance(node, ast.Call) and dotted(node.func) in DANGEROUS_CALLS:
            return f"The test runs hidden code ({dotted(node.func)})."
        elif isinstance(node, ast.arg) and node.arg in FIXTURES:
            return f"The test uses {node.arg}, which can replace code or change the environment."

    problem = check_clock(tree)
    if problem:
        return problem
    if quote is not None and not find_quote(quote, files):
        return "source_quote is not in the project's files. Copy one full sentence exactly."
    return ""


def check_clock(tree: ast.AST) -> str:
    """time_machine.travel(<UTC datetime>) switches the whole process to UTC and hides timezone bugs."""
    values = {target.id: node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
              for target in node.targets if isinstance(target, ast.Name)}

    def is_timestamp(node: ast.AST | None) -> bool:
        for _ in range(5):
            if not isinstance(node, ast.Name):
                break
            node = values.get(node.id)
        if isinstance(node, ast.Constant):
            return isinstance(node.value, (int, float))
        return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "timestamp")

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and dotted(node.func).split(".")[-1] == "travel":
            target = node.args[0] if node.args else next(
                (k.value for k in node.keywords if k.arg == "destination"), None)
            if not is_timestamp(target):
                return ("Freeze the clock with a timestamp: call .timestamp() on the datetime. "
                        "Passing a datetime switches the process to its timezone and hides the bug.")
    return ""


def check_sides(code: str) -> str:
    """The project's result must be on the left and a fixed expected value on the right.

    Otherwise a test that swaps the two would look like the reported bug.
    """
    tree = ast.parse(code)
    values = {target.id: node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
              for target in node.targets if isinstance(target, ast.Name)}

    def is_fixed(node: ast.AST | None) -> bool:
        for _ in range(5):
            if not isinstance(node, ast.Name):
                break
            node = values.get(node.id)
        try:
            ast.literal_eval(node)
            return True
        except (ValueError, TypeError, SyntaxError):
            return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            test = node.test
            if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                    and not is_fixed(test.left) and is_fixed(test.comparators[0])):
                return ("Use one plain `assert result == expected`, with the project's result on the left "
                        "and the expected value written as a fixed value on the right.")
    return ""


def as_value(text: str) -> object:
    """Read '2027', "'a'" or 'np.float32(2.0)' as a plain value, so that 2027 equals 2027.0."""
    text = text.strip()
    wrapped = re.fullmatch(r"(?:np|numpy)\.\w+\((.*)\)", text)
    if wrapped:
        text = wrapped.group(1).strip()
    try:
        value = ast.literal_eval(text)
        hash(value)
        return value
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return text


def compared_values(message: str) -> tuple[object, object] | None:
    """Read both sides of pytest's 'assert 2027 == 2026'.

    When pytest adds an explanation, as for text and lists, it starts with 'AssertionError: '.
    """
    for line in message.splitlines():
        line = line.removeprefix("AssertionError: ")
        if not line.startswith("assert "):
            continue
        text = line.removeprefix("assert ")
        try:
            found = ast.parse(text, mode="eval").body
        except (SyntaxError, ValueError):
            found = None  # Not plain values, such as an object's repr.
        if isinstance(found, ast.Compare):
            if len(found.ops) != 1 or not isinstance(found.ops[0], ast.Eq):
                return None
            sides = (found.left, found.comparators[0])
            actual, expected = (as_value(ast.get_source_segment(text, side) or "") for side in sides)
            return actual, expected
        sides = text.split(" == ")
        return (as_value(sides[0]), as_value(sides[1])) if len(sides) == 2 else None
    return None


def crash_in(output: str) -> tuple[str, str] | None:
    """The error type and message at the end of a traceback."""
    if "Traceback (most recent call last)" not in output:
        return None
    for line in reversed(output.strip().splitlines()):
        match = re.match(r"([A-Za-z_][\w.]*)(?:: (.*))?$", line)
        if match:
            return match[1].split(".")[-1], (match[2] or "").strip()
    return None


def check_failure(runs: list[Run], report: Report) -> tuple[bool, str]:
    """Compare a failure on the reporter's setup with the report.

    Returns (matches, reason). An empty reason with False means nothing could be compared,
    so the reporter has to confirm the symptom.
    """
    run = runs[0]
    crash = crash_in(report.output)
    if crash:
        kind, text = crash
        got = run.message.splitlines()[0].partition(": ")[2] if run.message else ""
        if run.error_type.split(".")[-1] != kind:
            return False, f"The test failed with {run.error_type}, but the reporter saw {kind}."
        if text and without_places(text) not in without_places(got):
            return False, f"The test's error was {got!r}, but the reporter saw {text!r}."
        return True, ""
    if run.error_type != "AssertionError":
        return False, f"The test crashed with {run.message[:200]!r}, but the reporter saw a wrong value."
    if not report.actual:
        return False, ""
    values = compared_values(run.message)
    if values is None:
        return False, "The failure does not show two values. Use one plain `assert actual == expected`."
    actual = as_value(report.actual)
    if values[0] != actual:
        return False, f"The project returned {values[0]!r} in the test, but the reporter saw {actual!r}."
    if report.expected:
        expected = as_value(report.expected)
        if values[1] != expected:
            return False, f"The test expects {values[1]!r}, but the reporter expected {expected!r}."
    return True, ""


def check_runs(runs: list[Run], report: Report) -> tuple[str, str]:
    """Judge the runs on the reporter's setup.

    Returns a state and a reason: accepted, unconfirmed, flaky, passed, broken or mismatch.
    """
    outcome = summarize(runs)
    if outcome == "FLAKY":
        return "flaky", "The result changed between identical runs."
    if outcome == "ERROR":
        broken = next(run for run in runs if run.outcome == "ERROR")
        return "broken", f"The test could not run: {broken.message}"
    if outcome == "PASS":
        return "passed", "The test passed on the reporter's setup, so it does not show the bug."
    matches, reason = check_failure(runs, report)
    if matches:
        return "accepted", "It fails in the way the reporter described."
    return ("mismatch", reason) if reason else ("unconfirmed", "The report has no value to compare with.")

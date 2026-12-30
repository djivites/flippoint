"""Tests of the real containers. They need Docker."""

import subprocess
import uuid

import pytest

from backend.models import Setup
from backend.proof.runner import Runner

pytestmark = pytest.mark.docker
SETUP = Setup(python="3.12", packages={"packaging": "24.2"})


def run(tmp_path, code, setup=SETUP, **options):
    test = tmp_path / "test_case.py"
    test.write_text(code, encoding="utf-8")
    return Runner(tmp_path, test, **options).run(setup)


def test_pass_repeats(tmp_path):
    test = tmp_path / "test_case.py"
    test.write_text("def test_a(): assert True")
    assert [r.outcome for r in Runner(tmp_path, test).repeat(SETUP, 3)] == ["PASS"] * 3


@pytest.mark.parametrize("code, outcome, kind", [
    ("def test_a(): assert 1 == 2", "FAIL", "AssertionError"),
    ("def test_a(): raise KeyError('x')", "FAIL", "KeyError"),
    ("import missing_package\ndef test_a(): pass", "ERROR", "SetupError"),
    ("def test_a():\n    import missing_package", "ERROR", "ModuleNotFoundError"),
    ("import pytest\n@pytest.fixture\ndef f(): raise ValueError\ndef test_a(f): pass",
     "ERROR", "SetupError"),
    ("import pytest\ndef test_a(): pytest.skip('no')", "ERROR", "Skipped"),
    ("x = 1", "ERROR", "NoTests"),
    ("import os\ndef test_a(): os._exit(0)", "ERROR", "NoReport"),
])
def test_outcomes(tmp_path, code, outcome, kind):
    result = run(tmp_path, code)
    assert (result.outcome, result.error_type) == (outcome, kind)


@pytest.mark.parametrize("missing, crash, outcome", [
    ("distutils", ("ModuleNotFoundError", "No module named 'distutils'"), "FAIL"),
    ("distutils", ("ModuleNotFoundError", "No module named 'numpy'"), "ERROR"),
    ("distutils", None, "ERROR"),
])
@pytest.mark.parametrize("inside", [True, False], ids=["in test", "at top"])
def test_missing_module_counts_only_if_reported(tmp_path, missing, crash, outcome, inside):
    (tmp_path / "ver.py").write_text(f"import {missing}\ndef f(): return 1\n")
    test = tmp_path / "test_case.py"
    test.write_text("def test_a():\n    from ver import f\n    assert f() == 1" if inside
                    else "from ver import f\ndef test_a(): assert f() == 1")
    runner = Runner(tmp_path, test)
    runner.crash = crash
    assert runner.run(SETUP).outcome == outcome


def test_reported_import_error_matches_from_another_machine(tmp_path):
    (tmp_path / "app.py").write_text("from json import nothing\ndef f(): return 1\n")
    test = tmp_path / "test_case.py"
    test.write_text("from app import f\ndef test_a(): assert f() == 1")
    runner = Runner(tmp_path, test)
    runner.crash = ("ImportError", "cannot import name 'nothing' from 'json' (/home/me/json/__init__.py)")
    assert runner.run(SETUP).outcome == "FAIL"


def test_missing_module_in_the_test_itself_is_an_error(tmp_path):
    test = tmp_path / "test_case.py"
    test.write_text("import distutils\ndef test_a(): pass")
    runner = Runner(tmp_path, test)
    runner.crash = ("ModuleNotFoundError", "No module named 'distutils'")
    assert runner.run(SETUP).outcome == "ERROR"


def test_missing_version_is_an_error(tmp_path):
    setup = Setup(python="3.12", packages={"packaging": "0.0.999"})
    result = run(tmp_path, "def test_a(): pass", setup)
    assert (result.outcome, result.error_type) == ("ERROR", "BuildError")


@pytest.mark.parametrize("tz", ["UTC+4", "Mars/Base"])
def test_unknown_timezone_is_an_error(tmp_path, tz):
    result = run(tmp_path, "def test_a(): pass", SETUP.model_copy(update={"tz": tz}))
    assert result.error_type == "BadTimezone"


def test_container_is_locked_down(tmp_path):
    code = """
import os, socket, pytest
def test_a():
    assert os.getuid() == 1000
    with pytest.raises(OSError):
        open("/project/new.txt", "w")
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 53), timeout=3)
"""
    assert run(tmp_path, code).outcome == "PASS"


def test_timeout_removes_the_container(tmp_path, monkeypatch):
    fixed = uuid.uuid4()
    monkeypatch.setattr("backend.proof.runner.uuid.uuid4", lambda: fixed)
    result = run(tmp_path, "import time\ndef test_a(): time.sleep(50)", timeout=6)
    assert result.error_type == "Timeout"
    names = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}"],
                           capture_output=True, text=True, timeout=30).stdout
    assert fixed.hex[:12] not in names

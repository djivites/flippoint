"""Run one test in a locked-down container and return PASS, FAIL or ERROR."""

import hashlib
import json
import re
import subprocess
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.models import Run, Setup
from backend.proof.flips import without_places

RUN_TIMEOUT = 60
BUILD_TIMEOUT = 300
# The container has no network, so the test tools must already be in the image.
TEST_TOOLS = {"pytest": "9.2.0", "time-machine": "3.6.0"}
# The newest test tools need Python 3.11, so an older Python gets the last ones that support it.
OLD_TEST_TOOLS = {"3.8": {"pytest": "8.3.5", "time-machine": "2.15.0"},
                  "3.9": {"pytest": "8.4.2", "time-machine": "2.19.0"},
                  "3.10": {"pytest": "8.4.2", "time-machine": "2.19.0"}}
BAD_TIMEZONE = 97

# An unknown TZ silently means UTC, which would give a false PASS, so stop instead.
START = (
    'case "$TZ" in "<"*) ;; *) [ -f "/usr/share/zoneinfo/$TZ" ] || exit %d ;; esac; exec "$@"'
    % BAD_TIMEZONE
)


# Every container that runs someone else's code gets these limits.
LOCKED = ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
          "--memory", "512m", "--cpus", "1", "--pids-limit", "128", "--user", "1000:1000",
          "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp"]


def error(kind: str, message: str) -> Run:
    return Run(outcome="ERROR", error_type=kind, message=message.strip()[-1000:])


def dockerfile(setup: Setup) -> str:
    tools = OLD_TEST_TOOLS.get(".".join(setup.python.split(".")[:2]), TEST_TOOLS)
    packages = {**tools, **setup.packages}
    install = ["uv", "pip", "install", "--system", "--link-mode", "copy", "--only-binary", ":all:"]
    install += [f"{name}=={version}" for name, version in sorted(packages.items())]
    return (
        f"FROM python:{setup.python}-slim\n"
        'RUN ["pip", "install", "--no-cache-dir", "--only-binary", ":all:", "uv"]\n'
        # Builds share downloaded packages. The cache is not part of the image.
        f"RUN --mount=type=cache,target=/root/.cache/uv {json.dumps(install)}\n"
    )


def reported_crash(detail: str, crash: tuple[str, str] | None) -> Run | None:
    """A crash while loading the project is a real failure only if it is the crash that was reported.

    Without this, "No module named 'distutils'" always looks like a broken setup.
    """
    # pytest runs in the project folder, so it writes project files as relative paths.
    if crash is None or not re.search(r"^(?:/project/)?[^/\s:][^\s:]*\.py:\d+: ", detail, re.MULTILINE):
        return None  # The project's own code must be part of the traceback.
    kind, text = crash
    errors = re.findall(r"^E\s+((?:[\w.]+\.)?(\w+)(?:: .*)?)$", detail, re.MULTILINE)
    if not errors:
        return None
    message, found = errors[-1]
    if found != kind or without_places(text) not in without_places(message):
        return None
    return Run(outcome="FAIL", error_type=kind, message=message[:1000])


def read_report(path: Path, exit_code: int, crash: tuple[str, str] | None = None) -> Run:
    """Read the pytest XML. The exit code alone cannot tell a broken fixture from a failed test."""
    if path.is_symlink() or not path.is_file():
        return error("NoReport", f"pytest wrote no report (exit code {exit_code})")
    try:
        cases = list(ET.parse(path).getroot().iter("testcase"))
    except ET.ParseError as problem:
        return error("BadReport", str(problem))
    if not cases:
        return error("NoTests", "pytest found no tests")

    failure = None
    for case in cases:
        broken = case.find("error")
        if broken is not None:
            detail = f"{broken.get('message', '')}\n{broken.text or ''}"
            return reported_crash(detail, crash) or error("SetupError", detail)
        if case.find("skipped") is not None:
            return error("Skipped", "the test was skipped")
        if failure is None:
            failure = case.find("failure")

    if failure is None:
        if exit_code != 0:
            return error("BadExit", f"no failed test, but pytest exited with {exit_code}")
        return Run(outcome="PASS")
    if exit_code != 1:
        return error("BadExit", f"a test failed, but pytest exited with {exit_code}")

    message = failure.get("message", "")
    # pytest shortens "AssertionError: assert ..." to "assert ...".
    match = re.match(r"([A-Za-z_][\w.]*)(?::|$)", message)
    kind = match.group(1) if match else "AssertionError"
    if kind.split(".")[-1] == "ModuleNotFoundError":
        return reported_crash(failure.text or "", crash) or error("ModuleNotFoundError", message)
    return Run(outcome="FAIL", error_type=kind, message=message[:1000])


class Runner:
    """Runs one test file of one project in any setup."""

    def __init__(self, project: Path, test: Path, timeout: int = RUN_TIMEOUT):
        self.project = Path(project).resolve(strict=True)
        self.test = Path(test).resolve(strict=True)
        self.timeout = timeout
        # The error type and message the reporter saw, if the app crashed.
        self.crash: tuple[str, str] | None = None
        self._images: dict[str, str | Run] = {}

    def image(self, setup: Setup) -> str | Run:
        """Return the image name, building it if needed, or an ERROR run."""
        text = dockerfile(setup)
        if text not in self._images:
            self._images[text] = self._build(text)
        return self._images[text]

    def _build(self, text: str) -> str | Run:
        tag = "flippoint:" + hashlib.sha256(text.encode()).hexdigest()[:16]
        try:
            found = subprocess.run(
                ["docker", "image", "inspect", tag], capture_output=True, timeout=30
            )
            if found.returncode == 0:
                return tag
            built = subprocess.run(
                ["docker", "build", "-t", tag, "-"],
                input=text, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=BUILD_TIMEOUT,
            )
        except FileNotFoundError:
            return error("DockerError", "docker command not found")
        except subprocess.TimeoutExpired:
            return error("BuildTimeout", "building the image took too long")
        return tag if built.returncode == 0 else error("BuildError", built.stderr)

    def run(self, setup: Setup) -> Run:
        image = self.image(setup)
        if isinstance(image, Run):
            return image
        name = f"flippoint-{uuid.uuid4().hex[:12]}"
        with tempfile.TemporaryDirectory(prefix="flippoint-", ignore_cleanup_errors=True) as folder:
            out = Path(folder)
            out.chmod(0o777)  # The container user is not the host user on Linux.
            command = [
                *LOCKED, "--name", name,
                "--mount", f"type=bind,source={self.project},target=/project,readonly",
                "--mount", f"type=bind,source={self.test},target=/test/{self.test.name},readonly",
                "--mount", f"type=bind,source={out},target=/out",
                "--workdir", "/project", "-e", f"TZ={setup.tz}", "-e", "PYTHONPATH=/project",
                image, "sh", "-c", START, "sh",
                "python", "-m", "pytest", f"/test/{self.test.name}", "-q",
                "-p", "no:cacheprovider", "--junitxml=/out/report.xml",
            ]
            started = time.monotonic()
            try:
                done = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                # Stopping `docker run` can leave the container alive, so remove it by name.
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
                return error("Timeout", f"stopped after {self.timeout} seconds")
            seconds = round(time.monotonic() - started, 2)
            if done.returncode == BAD_TIMEZONE:
                result = error("BadTimezone", f"the container does not know timezone {setup.tz}")
            elif done.returncode >= 125:
                result = error("ContainerError", done.stderr or f"exit code {done.returncode}")
            else:
                result = read_report(out / "report.xml", done.returncode, self.crash)
            return result.model_copy(update={"seconds": seconds})

    def printed(self, setup: Setup) -> str | Run:
        """Run the test file as a plain script and return what it prints, or an ERROR run."""
        image = self.image(setup)
        if isinstance(image, Run):
            return image
        name = f"flippoint-{uuid.uuid4().hex[:12]}"
        command = [*LOCKED, "--name", name,
                   "--mount", f"type=bind,source={self.project},target=/project,readonly",
                   "--mount", f"type=bind,source={self.test},target=/test/{self.test.name},readonly",
                   "--workdir", "/project", "-e", f"TZ={setup.tz}", "-e", "PYTHONPATH=/project",
                   image, "sh", "-c", START, "sh", "python", f"/test/{self.test.name}"]
        try:
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=self.timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
            return error("Timeout", f"stopped after {self.timeout} seconds")
        return done.stdout if done.returncode == 0 else error("ContainerError", done.stderr or "the script stopped")

    def repeat(self, setup: Setup, times: int = 3) -> list[Run]:
        """Run the same thing several times. Each run gets its own container."""
        self.image(setup)  # Build once, before the parallel runs.
        with ThreadPoolExecutor(max_workers=3) as pool:
            return list(pool.map(self.run, [setup] * times))

"""Find the packages that an install would have given on a past date. Nothing is installed or run here."""

import platform
import subprocess
import sys
from datetime import datetime

from backend.models import Setup


class PackageError(Exception):
    """The packages could not be found. The message is safe to show."""


def requirement(name: str, version: str) -> str:
    Setup(python="3.12", packages={name: version or "0"})  # Refuses anything that is not a plain name and version.
    return f"{name}=={version}" if version else name


def packages_on(wanted: dict[str, str], python: str, moment: datetime) -> dict[str, str]:
    """Exact versions, with dependencies, as they were at `moment`. An empty version means the newest then."""
    chip = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    command = [sys.executable, "-m", "uv", "pip", "compile", "-", "--no-config",
               "--default-index", "https://pypi.org/simple", "--python-version", python,
               "--python-platform", f"{chip}-manylinux_2_28", "--only-binary", ":all:",
               "--exclude-newer", moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "--no-header", "--no-annotate", "--quiet"]
    lines = "\n".join(requirement(name, version) for name, version in wanted.items())
    try:
        done = subprocess.run(command, input=lines, capture_output=True, text=True, encoding="utf-8", timeout=90)
    except subprocess.TimeoutExpired as error:
        raise PackageError("Looking up the packages took too long.") from error
    if done.returncode:
        raise PackageError(f"These packages could not be installed together: {', '.join(lines.splitlines())}.")
    found = dict(line.split(" ")[0].split("==") for line in done.stdout.splitlines() if "==" in line)
    if not found:
        raise PackageError("No packages were found.")
    return found


def packages_before(wanted: dict[str, str], python: str, moment: datetime) -> dict[str, str]:
    """The same at an earlier date. A version that did not exist yet is replaced by the newest one then."""
    then = {}
    for name, version in wanted.items():
        try:
            packages_on({name: version}, python, moment)
            then[name] = version
        except PackageError:
            then[name] = ""
    return packages_on(then, python, moment)

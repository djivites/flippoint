"""Suggest where to look in the code. This is never proof and never changes the verdict."""

import re

from backend.models import Location, Report
from backend.proof.gate import crash_in
from backend.services.ai import AI, AIError


def verified(location: Location | None, files: dict[str, str]) -> Location | None:
    """Keep a suggestion only if that exact line exists in that file."""
    if location is None or not location.file.endswith(".py") or location.file not in files:
        return None
    lines = files[location.file].splitlines()
    if not 1 <= location.line <= len(lines):
        return None
    real = lines[location.line - 1].strip()
    return location if real and real == location.text.strip() else None


def from_traceback(output: str, files: dict[str, str]) -> Location | None:
    """The last line of a crash that is inside the project's own code."""
    lines = output.splitlines()
    for index in range(len(lines) - 2, -1, -1):
        match = re.match(r'\s*File "(.+)", line (\d+)', lines[index])
        if not match:
            continue
        path = match[1].replace("\\", "/")
        if "site-packages/" in path:
            continue
        for name in files:
            if path == name or path.endswith("/" + name):
                found = verified(Location(file=name, line=int(match[2]), text=lines[index + 1].strip(),
                                          reason="The crash happened on this line."), files)
                if found:
                    return found
    return None


def where_to_look(report: Report, switch: str, failure: str, files: dict[str, str],
                  ai: AI | None) -> Location | None:
    if crash_in(report.output):
        return from_traceback(report.output, files)
    if ai is None:
        return None
    code = {name: text for name, text in files.items() if name.endswith(".py")}
    try:
        return verified(ai.where_to_look(code, switch, failure), files)
    except AIError:
        return None

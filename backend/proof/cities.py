"""Run the accepted test as if the reporter lived in another city."""

import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.models import Case, FlipResult
from backend.proof.flip_point import label
from backend.proof.flips import RunsTests, same_failure, summarize, with_value
from backend.proof.runner import TEST_TOOLS

# City: timezone name, longitude, latitude. Only these reach a container.
CITIES = {
    "Los Angeles": ("America/Los_Angeles", -118.2, 34.1),
    "New York": ("America/New_York", -74.0, 40.7),
    "São Paulo": ("America/Sao_Paulo", -46.6, -23.6),
    "London": ("Europe/London", -0.1, 51.5),
    "Paris": ("Europe/Paris", 2.4, 48.9),
    "Nairobi": ("Africa/Nairobi", 36.8, -1.3),
    "Dubai": ("Asia/Dubai", 55.3, 25.2),
    "Delhi": ("Asia/Kolkata", 77.2, 28.6),
    "Singapore": ("Asia/Singapore", 103.8, 1.4),
    "Tokyo": ("Asia/Tokyo", 139.7, 35.7),
    "Sydney": ("Australia/Sydney", 151.2, -33.9),
    "Auckland": ("Pacific/Auckland", 174.8, -36.8),
}


def timezone_cause(flips: FlipResult | None):
    """The timezone difference, if it is a proven cause."""
    if flips is None:
        return None
    causes = [flips.pair.first, flips.pair.second] if flips.pair else \
        [f.difference for f in flips.flips if f.status == "switch"]
    return next((c for c in causes if c.kind == "timezone"), None)


def city_list() -> list[dict]:
    return [{"name": name, "tz": tz, "lon": lon, "lat": lat} for name, (tz, lon, lat) in CITIES.items()]


def offset_at(tz: str, moment: str) -> str:
    """The city's offset when the bug was reported, or "" if that moment is not known."""
    try:
        when = datetime.fromisoformat(moment)
    except ValueError:
        return ""
    if when.tzinfo is None:
        return ""
    return label(round(when.astimezone(ZoneInfo(tz)).utcoffset().total_seconds() / 60))


def run_city(runner: RunsTests, case: Case, flips: FlipResult, name: str) -> dict:
    """Three new runs on the reporter's setup, with only the timezone changed."""
    tz = CITIES[name][0]
    runs = runner.repeat(with_value(case.report.setup, timezone_cause(flips), tz), 3)
    outcome = summarize(runs)
    if outcome == "FAIL" and not same_failure(runs, flips.reporter_runs[0]):
        outcome = "OTHER FAILURE"
    message = next((r.message.splitlines()[0] for r in runs if r.message), "")
    return {"city": name, "tz": tz, "offset": offset_at(tz, case.report.captured_at), "outcome": outcome,
            "runs": len(runs), "seconds": round(max(r.seconds for r in runs), 1), "message": message[:300]}


def one_line(text: str) -> str:
    """Safe inside a Python comment: strangers write issues, and a new line would become code."""
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in text)).strip()[:200]


def test_file(case: Case, flips: FlipResult, code: str, workaround: str = "") -> str:
    """The approved test as a file for the project, with where it came from at the top."""
    needs = " ".join(f"{name}=={version}" for name, version in TEST_TOOLS.items()
                     if name == "pytest" or name.replace("-", "_") in code)
    setup = case.report.setup
    lines = [f"Regression test for: {one_line(case.issue)}", "Written with FlipPoint and approved by a maintainer.", "",
             f"The switch: {one_line(flips.cause_text)}",
             f"It failed 3 of 3 runs with Python {setup.python} and TZ={setup.tz}, and passed on the working setup.",
             *([f"Tested workaround: {one_line(workaround)}"] if workaround else []), "",
             f"Install: pip install {needs}",
             f"Run it from the project's own folder: python -m pytest {Path(case.test or 'test_issue.py').name}"]
    return "\n".join(f"# {line}".rstrip() for line in lines) + "\n\n" + code.strip() + "\n"

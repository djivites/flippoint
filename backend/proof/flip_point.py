"""Find the timezone offset where a bug starts, and test the workaround."""

import re
from collections.abc import Callable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.models import Difference, FlipPoint, OffsetResult, Run, Setup, Workaround
from backend.proof.flips import RunsTests, same_failure, summarize, with_value

STEP = 30
# Checked as well as the search range, in case the bug comes and goes.
EXTRA_OFFSETS = [-720, -300, 840]
# Places without daylight saving time, so their offset does not depend on the date.
PLACES = {"Phoenix": -420, "Bogota": -300, "Dubai": 240, "Karachi": 300, "India": 330,
          "Nepal": 345, "Dhaka": 360, "Bangkok": 420, "Singapore": 480, "Tokyo": 540,
          "Brisbane": 600}


def label(minutes: int) -> str:
    sign = "-" if minutes < 0 else "+"
    return f"UTC{sign}{abs(minutes) // 60}:{abs(minutes) % 60:02d}"


def tz_value(minutes: int) -> str:
    """Return a TZ value. The sign after the name is reversed: UTC+4:00 is <+04>-4."""
    hours, rest = divmod(abs(minutes), 60)
    sign, reverse = ("-", "") if minutes < 0 else ("+", "-")
    name = f"{sign}{hours:02d}" + (f"{rest:02d}" if rest else "")
    return f"<{name}>{reverse}{hours}" + (f":{rest:02d}" if rest else "")


def possible_offsets(tz: str) -> list[int]:
    """Offsets a timezone uses during the year. The test's own date is not known here."""
    match = re.fullmatch(r"<[+-]\d+>(-?)(\d+)(?::(\d+))?", tz)
    if match:
        minutes = int(match[2]) * 60 + int(match[3] or 0)
        return [minutes if match[1] else -minutes]
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        return []
    year = datetime.now(timezone.utc).year
    found = []
    for month in range(1, 13):
        minutes = round(datetime(year, month, 1, tzinfo=zone).utcoffset().total_seconds() / 60)
        if minutes not in found:
            found.append(minutes)
    return found


def find_flip_point(runner: RunsTests, reporter: Setup, difference: Difference,
                    reference: Run,
                    tell: Callable[[str], None] = lambda text: None) -> FlipPoint:
    """Search on the reporter's setup, changing only the timezone."""
    tested: dict[int, str] = {}

    def check(minutes: int, times: int = 1) -> str:
        if times > 1 or minutes not in tested:
            runs = runner.repeat(with_value(reporter, difference, tz_value(minutes)), times)
            outcome = summarize(runs)
            if outcome == "FAIL" and not same_failure(runs, reference):
                outcome = "OTHER FAILURE"
            # A repeat that disagrees with an earlier run is flaky.
            tested[minutes] = outcome if tested.get(minutes, outcome) == outcome else "FLAKY"
            tell(f"{label(minutes)}: {tested[minutes]}")
        return tested[minutes]

    def finish(note: str, passes: int | None = None, fails: int | None = None) -> FlipPoint:
        return FlipPoint(
            passes_at=passes, fails_at=fails, note=note,
            tested=[OffsetResult(minutes=m, outcome=tested[m]) for m in sorted(tested)],
        )

    good = next((m for m in possible_offsets(difference.working or "") if check(m) == "PASS"), None)
    bad = next((m for m in possible_offsets(difference.reporter or "") if check(m) == "FAIL"), None)
    if good is None or bad is None:
        return finish("No boundary: fixed offsets do not repeat what the named timezones did.")

    while True:
        low, high = sorted((good, bad))
        between = [m for m in range(-720, 841, STEP) if low < m < high]
        if not between:
            break
        middle = between[len(between) // 2]
        outcome = check(middle)
        if outcome == "PASS":
            good = middle
        elif outcome == "FAIL":
            bad = middle
        else:
            return finish(f"No boundary: {label(middle)} gave {outcome}.")

    if check(good, 3) != "PASS" or check(bad, 3) != "FAIL":
        return finish("No boundary: the values next to it did not repeat 3 of 3 times.")
    for minutes in EXTRA_OFFSETS:
        check(minutes)
    outcomes = [tested[m] for m in sorted(tested)]
    if set(outcomes) != {"PASS", "FAIL"}:
        return finish("No boundary: some offsets gave an unclear result.")
    if sum(a != b for a, b in zip(outcomes, outcomes[1:])) != 1:
        return finish("No boundary: the result switches more than once.")
    return finish("", good, bad)


def expected_places(point: FlipPoint) -> list[str]:
    """Places on the failing side whose offset was not tested."""
    if point.fails_at is None or point.passes_at is None:
        return []
    tested = {item.minutes for item in point.tested}
    later = point.fails_at > point.passes_at
    return [name for name, minutes in PLACES.items() if minutes not in tested
            and (minutes >= point.fails_at if later else minutes <= point.fails_at)]


def check_workaround(runner: RunsTests, reporter: Setup, *differences: Difference) -> Workaround:
    """Test the known-good values on the reporter's setup.

    The nearest passing offset is not used: it passes only at the time fixed in the test,
    and the bug would return a few minutes later.
    """
    setup, settings = reporter, []
    for difference in differences:
        setup = with_value(setup, difference, difference.working)
        name = "TZ" if difference.kind == "timezone" else difference.name
        if difference.working is None:
            settings.append(f"uninstall {name}")
        else:
            equals = "==" if difference.kind == "package" else "="
            settings.append(f"{name}{equals}{difference.working}")
    runs = runner.repeat(setup, 3)
    return Workaround(setting=" and ".join(settings), works=summarize(runs) == "PASS", runs=runs)

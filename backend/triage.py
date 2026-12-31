"""The maintainer's list: every investigated issue once, with what to do next."""

import json
from pathlib import Path

from backend.models import Result, Verdict
from backend.storage.store import Record

# The most settled first, so the top of the list is work a maintainer can finish now.
ORDER = [Verdict.SWITCH_FOUND, Verdict.FAILS_EVERYWHERE, Verdict.SWITCH_NOT_FOUND, Verdict.NEED_INFO,
         Verdict.NOT_REPRODUCED, Verdict.FLAKY, Verdict.COULD_NOT_TEST]


def next_step(result: Result) -> str:
    if result.verdict is Verdict.SWITCH_FOUND:
        fix = f"Tell the reporter to use {result.workaround.setting}. " \
            if result.workaround and result.workaround.works else ""
        return fix + ("Then fix the code." if result.approved else "Approve the test.")
    if result.verdict is Verdict.FAILS_EVERYWHERE:
        return "Check that the test is right. If it is, fix the code." if result.needs_human_check else "Fix the code."
    if result.verdict is Verdict.NEED_INFO:
        missing = result.facts.missing if result.facts else []
        return f"Ask the reporter for: {', '.join(missing[:3])}." if missing else "Ask the reporter to confirm the symptom."
    return {
        Verdict.SWITCH_NOT_FOUND: "Look outside Python, packages and timezone.",
        Verdict.NOT_REPRODUCED: "Ask the reporter for exact steps.",
        Verdict.FLAKY: "Make the result repeatable first.",
        Verdict.COULD_NOT_TEST: "Check that the reported versions still install.",
    }[result.verdict]


def known_answer(folder: Path) -> bool | None:
    """Whether the verdict is right, for evaluation cases only. Their answers are known."""
    try:
        return bool(json.loads((folder / "score.json").read_text(encoding="utf-8"))["right"])
    except (OSError, ValueError, KeyError):
        return None


def triage(records: list[Record]) -> list[dict]:
    """The newest result for each issue. `records` must be newest first."""
    rows = {}
    for record in records:
        result = record.result
        rows.setdefault(result.issue.strip(), {
            "id": record.id, "issue": result.issue.strip().splitlines()[0][:140] if result.issue.strip() else "No text",
            "verdict": result.verdict.value,
            "cause": result.flips.cause_text if result.flips and result.verdict is Verdict.SWITCH_FOUND else "",
            "next": next_step(result), "correct": known_answer(Path(record.folder))})
    places = {verdict.value: place for place, verdict in enumerate(ORDER)}
    return sorted(rows.values(), key=lambda row: places[row["verdict"]])

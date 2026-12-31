"""Data formats shared by every module."""

import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Outcome = Literal["PASS", "FAIL", "ERROR"]
# FLAKY: the repeats disagree.
Summary = Literal["PASS", "FAIL", "ERROR", "FLAKY"]


class Setup(BaseModel):
    """One environment. Values reach a Dockerfile, so their characters are restricted."""

    model_config = ConfigDict(extra="forbid")

    python: str
    packages: dict[str, str] = {}
    tz: str = "UTC"

    @field_validator("python")
    @classmethod
    def check_python(cls, value: str) -> str:
        if not re.fullmatch(r"3\.\d+(\.\d+)?", value):
            raise ValueError("use a version such as 3.12 or 3.12.4")
        return value

    @field_validator("packages")
    @classmethod
    def check_packages(cls, value: dict[str, str]) -> dict[str, str]:
        clean = {}
        for name, version in value.items():
            if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?", name):
                raise ValueError(f"bad package name: {name!r}")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.!+_-]*", version):
                raise ValueError(f"bad version for {name}: {version!r}")
            # Typing_Extensions and typing-extensions are the same package.
            clean[re.sub(r"[-_.]+", "-", name).lower()] = version
        return clean

    @field_validator("tz")
    @classmethod
    def check_tz(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_+\-/<>:]+", value) or value.startswith("/"):
            raise ValueError(f"bad timezone: {value!r}")
        return value


class Run(BaseModel):
    outcome: Outcome
    error_type: str = ""
    message: str = ""
    seconds: float = 0.0


class Report(BaseModel):
    """What the reporter's machine showed."""

    command: str = ""
    expected: str = ""
    actual: str = ""
    output: str = ""
    # Local time with its UTC offset. Bugs about dates cannot be repeated without it.
    captured_at: str = ""
    os: str = ""
    exit_code: int | None = None
    locale: str = ""
    # Local or Windows-only packages. They are not in `setup`, so they are not tested.
    skipped_packages: list[str] = []
    setup: Setup


class Case(BaseModel):
    """One issue to investigate. Paths are relative to the case file."""

    model_config = ConfigDict(extra="forbid")

    issue: str
    link: str = Field(default="", pattern=r"^(https://github\.com/[\w.-]+/[\w.-]+/issues/\d+)?$")
    note: str = ""  # Shown beside the link, such as how the project differs from the real one.
    project: str
    # Leave empty to have the AI write the test.
    test: str | None = None
    # A person checked that the test shows the reported symptom and that the expected value is right.
    test_confirmed: bool = False
    working: Setup
    report: Report

    @property
    def reporter(self) -> Setup:
        return self.report.setup


class Difference(BaseModel):
    kind: Literal["python", "package", "timezone"]
    name: str
    working: str | None
    reporter: str | None

    def __str__(self) -> str:
        return f"{self.name}: {self.working or 'not installed'} -> {self.reporter or 'not installed'}"


class Flip(BaseModel):
    """What happened when one difference was tested."""

    difference: Difference
    status: Literal["switch", "partial", "no effect", "could not test"]
    note: str = ""
    added: list[Run] = []
    removed: list[Run] = []


class PairRow(BaseModel):
    """One line of the four-run table, on the working setup."""

    first_on: bool
    second_on: bool
    runs: list[Run]


class Pair(BaseModel):
    """Two differences that explain the bug."""

    first: Difference
    second: Difference
    # together: both are needed. either: each one alone causes the bug.
    kind: Literal["together", "either"]
    table: list[PairRow]
    # The reporter's setup without both differences.
    removed: list[Run]


class FlipResult(BaseModel):
    working_runs: list[Run]
    reporter_runs: list[Run]
    flips: list[Flip] = []
    pair: Pair | None = None
    pair_note: str = ""
    untested: list[Difference] = []

    @property
    def switch(self) -> Difference | None:
        return next((f.difference for f in self.flips if f.status == "switch"), None)

    @property
    def causes(self) -> list[Difference]:
        """The proven switch, both parts of a proven pair, or nothing."""
        if self.switch:
            return [self.switch]
        return [self.pair.first, self.pair.second] if self.pair else []

    @property
    def cause_text(self) -> str:
        word = " or " if self.pair and self.pair.kind == "either" else " and "
        return word.join(str(cause) for cause in self.causes)


class OffsetResult(BaseModel):
    minutes: int
    outcome: Literal["PASS", "FAIL", "ERROR", "FLAKY", "OTHER FAILURE"]


class FlipPoint(BaseModel):
    """`fails_at` is empty when no boundary can be claimed; `note` says why."""

    passes_at: int | None = None
    fails_at: int | None = None
    tested: list[OffsetResult] = []
    note: str = ""


class Workaround(BaseModel):
    setting: str
    works: bool
    runs: list[Run]


class Verdict(str, Enum):
    COULD_NOT_TEST = "Could not test"
    FLAKY = "Flaky"
    NOT_REPRODUCED = "Not reproduced"
    NEED_INFO = "Need info"
    FAILS_EVERYWHERE = "Fails on all tested setups"
    SWITCH_NOT_FOUND = "Fails, switch not found"
    SWITCH_FOUND = "Switch found"


class IssueFacts(BaseModel):
    """What the AI understood from the issue."""

    symptom: str
    expected: str | None = None
    actual: str | None = None
    missing: list[str] = []


class WrittenTest(BaseModel):
    code: str
    expected_behaviour: str
    source_quote: str


class Attempt(BaseModel):
    """One test that went through the proof gate."""

    number: int
    code: str
    accepted: bool
    reason: str
    source_quote: str = ""


class Suspect(BaseModel):
    difference: Difference
    reason: str = ""
    link: str | None = None


class Location(BaseModel):
    """A suspected line. Suspected, not proven."""

    file: str
    line: int
    text: str
    reason: str


class Result(BaseModel):
    issue: str
    verdict: Verdict
    needs_human_check: bool = False
    test_confirmed: bool = False
    # A maintainer pressed approve.
    approved: bool = False
    notes: list[str] = []
    facts: IssueFacts | None = None
    attempts: list[Attempt] = []
    suspects: list[Suspect] = []
    # The names in the order FlipPoint would have used without a search.
    plain_order: list[str] = []
    flips: FlipResult | None = None
    flip_point: FlipPoint | None = None
    workaround: Workaround | None = None
    location: Location | None = None

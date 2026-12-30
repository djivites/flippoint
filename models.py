"""Data formats shared by every module."""

import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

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


class Case(BaseModel):
    """One issue to investigate. Paths are relative to the case file."""

    issue: str
    project: str
    test: str
    # A person checked that the test shows the reported symptom and that the expected value is right.
    test_confirmed: bool = False
    working: Setup
    reporter: Setup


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


class FlipResult(BaseModel):
    working_runs: list[Run]
    reporter_runs: list[Run]
    flips: list[Flip] = []
    untested: list[Difference] = []

    @property
    def switch(self) -> Difference | None:
        return next((f.difference for f in self.flips if f.status == "switch"), None)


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


class Result(BaseModel):
    issue: str
    verdict: Verdict
    flips: FlipResult
    flip_point: FlipPoint | None = None
    workaround: Workaround | None = None

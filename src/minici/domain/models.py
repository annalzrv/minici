from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from minici.domain.errors import ValidationError

NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class StepStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    TIMEOUT = "timeout"
    ERROR = "error"
    SKIPPED = "skipped"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"

    @property
    def is_finished(self) -> bool:
        return self in {RunStatus.PASSED, RunStatus.FAILED, RunStatus.ERROR}


class Trigger(StrEnum):
    MANUAL = "manual"
    SCHEDULE = "schedule"


@dataclass(frozen=True)
class Project:
    id: int
    name: str
    repo_url: str
    branch: str = "main"

    def __post_init__(self) -> None:
        if not NAME_PATTERN.fullmatch(self.name):
            raise ValidationError(
                f"invalid project name {self.name!r}: use lowercase letters, digits and dashes"
            )


@dataclass(frozen=True)
class Step:
    name: str
    argv: tuple[str, ...]
    timeout_s: float

    def __post_init__(self) -> None:
        if not NAME_PATTERN.fullmatch(self.name):
            raise ValidationError(f"invalid step name {self.name!r}")
        if not self.argv:
            raise ValidationError(f"step {self.name!r} has an empty command")
        if self.timeout_s <= 0:
            raise ValidationError(f"step {self.name!r} needs a positive timeout")


@dataclass(frozen=True)
class StepResult:
    step_name: str
    status: StepStatus
    exit_code: int | None
    duration_s: float
    output: str


@dataclass(frozen=True)
class Run:
    id: int
    project_id: int
    commit_sha: str
    trigger: Trigger
    status: RunStatus
    created_at: datetime
    only_step: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_message: str | None = None
    results: tuple[StepResult, ...] = ()

    def __post_init__(self) -> None:
        if not COMMIT_PATTERN.fullmatch(self.commit_sha):
            raise ValidationError(f"invalid commit {self.commit_sha!r}: expected 40 hex characters")


@dataclass(frozen=True)
class Schedule:
    project_id: int
    every_minutes: int
    next_due_at: datetime
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.every_minutes <= 0:
            raise ValidationError("schedule interval must be a positive number of minutes")

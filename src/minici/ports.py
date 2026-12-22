from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from minici.domain.models import Project, Run, Schedule, Step, StepStatus, Trigger


@dataclass(frozen=True)
class CommandResult:
    status: StepStatus
    exit_code: int | None
    duration_s: float
    output: str


class CommandRunner(Protocol):
    def run(self, argv: Sequence[str], cwd: Path, timeout_s: float) -> CommandResult: ...


class GitClient(Protocol):
    def resolve_branch(self, repo_url: str, branch: str) -> str: ...

    def checkout(self, repo_url: str, commit_sha: str, dest: Path) -> None: ...


class Storage(Protocol):
    def add_project(
        self, name: str, repo_url: str, branch: str, steps: Sequence[Step]
    ) -> Project: ...

    def get_project(self, name: str) -> Project: ...

    def get_project_by_id(self, project_id: int) -> Project: ...

    def list_projects(self) -> list[Project]: ...

    def remove_project(self, name: str) -> None: ...

    def get_steps(self, project_id: int) -> list[Step]: ...

    def create_run(
        self,
        project_id: int,
        commit_sha: str,
        trigger: Trigger,
        created_at: datetime,
        only_step: str | None = None,
    ) -> Run: ...

    def save_run(self, run: Run) -> None: ...

    def get_run(self, run_id: int) -> Run: ...

    def list_runs(self, project_id: int, limit: int = 20) -> list[Run]: ...

    def set_schedule(self, schedule: Schedule) -> None: ...

    def get_schedule(self, project_id: int) -> Schedule | None: ...

    def list_schedules(self) -> list[Schedule]: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class Notifier(Protocol):
    def run_finished(self, project: Project, run: Run) -> None: ...

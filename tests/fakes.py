from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from minici.domain.errors import GitError
from minici.domain.models import Project, Run, StepStatus
from minici.ports import CommandResult


@dataclass
class FakeClock:
    current: datetime = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current

    def advance(self, **delta: float) -> None:
        self.current += timedelta(**delta)


@dataclass
class FakeGit:
    head: str = "a" * 40
    commits: set[str] = field(default_factory=lambda: {"a" * 40})
    fail_clone: bool = False
    checkouts: list[tuple[str, Path]] = field(default_factory=list)

    def resolve_branch(self, repo_url: str, branch: str) -> str:
        if branch != "main":
            raise GitError(f"branch {branch!r} not found in {repo_url}")
        return self.head

    def checkout(self, repo_url: str, commit_sha: str, dest: Path) -> None:
        if self.fail_clone:
            raise GitError(f"git clone failed: repository {repo_url} not found")
        if commit_sha not in self.commits:
            raise GitError(f"commit {commit_sha} not found in {repo_url}")
        dest.mkdir(parents=True)
        self.checkouts.append((commit_sha, dest))


@dataclass
class FakeRunner:
    outcomes: dict[str, CommandResult] = field(default_factory=dict)
    calls: list[tuple[str, ...]] = field(default_factory=list)
    crash_on: str | None = None

    def run(self, argv: Sequence[str], cwd: Path, timeout_s: float) -> CommandResult:
        command = tuple(argv)
        self.calls.append(command)
        if command[0] == self.crash_on:
            raise RuntimeError("runner exploded")
        return self.outcomes.get(command[0], CommandResult(StepStatus.PASSED, 0, 0.1, "ok"))


def result(status: StepStatus, exit_code: int | None = None, output: str = "") -> CommandResult:
    return CommandResult(status, exit_code, 0.1, output)


@dataclass
class FakeNotifier:
    sent: list[tuple[str, int]] = field(default_factory=list)
    broken: bool = False

    def run_finished(self, project: Project, run: Run) -> None:
        if self.broken:
            raise ConnectionError("telegram is down")
        self.sent.append((project.name, run.id))

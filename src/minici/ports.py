from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from minici.domain.models import StepStatus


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

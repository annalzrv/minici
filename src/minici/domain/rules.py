from __future__ import annotations

import posixpath
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta

from minici.domain.errors import InvalidTransitionError, ValidationError
from minici.domain.models import (
    COMMIT_PATTERN,
    Run,
    RunStatus,
    Schedule,
    Step,
    StepResult,
    StepStatus,
)


def run_status(results: Sequence[StepResult]) -> RunStatus:
    statuses = {result.status for result in results}
    if not statuses or StepStatus.ERROR in statuses:
        return RunStatus.ERROR
    if statuses & {StepStatus.FAILED, StepStatus.TIMEOUT}:
        return RunStatus.FAILED
    if statuses == {StepStatus.PASSED}:
        return RunStatus.PASSED
    return RunStatus.ERROR


def start_run(run: Run, now: datetime) -> Run:
    if run.status is not RunStatus.QUEUED:
        raise InvalidTransitionError(f"run {run.id} is {run.status}, cannot start it")
    return replace(run, status=RunStatus.RUNNING, started_at=now)


def record_result(run: Run, result: StepResult) -> Run:
    if run.status is not RunStatus.RUNNING:
        raise InvalidTransitionError(f"run {run.id} is {run.status}, cannot add results")
    return replace(run, results=(*run.results, result))


def finish_run(run: Run, now: datetime) -> Run:
    if run.status is not RunStatus.RUNNING:
        raise InvalidTransitionError(f"run {run.id} is {run.status}, cannot finish it")
    return replace(run, status=run_status(run.results), finished_at=now)


def fail_run(run: Run, message: str, now: datetime) -> Run:
    if run.status.is_finished:
        raise InvalidTransitionError(f"run {run.id} is already {run.status}")
    return replace(
        run,
        status=RunStatus.ERROR,
        started_at=run.started_at or now,
        finished_at=now,
        error_message=message,
    )


def skipped(step: Step) -> StepResult:
    return StepResult(step.name, StepStatus.SKIPPED, None, 0.0, "")


def select_steps(steps: Sequence[Step], only_step: str | None) -> list[Step]:
    if not steps:
        raise ValidationError("project has no steps configured")
    if only_step is None:
        return list(steps)
    selected = [step for step in steps if step.name == only_step]
    if not selected:
        names = ", ".join(step.name for step in steps)
        raise ValidationError(f"no step named {only_step!r}; steps are: {names}")
    return selected


def validate_commit(commit_sha: str) -> str:
    sha = commit_sha.strip().lower()
    if not COMMIT_PATTERN.fullmatch(sha):
        raise ValidationError(f"invalid commit {commit_sha!r}: expected 40 hex characters")
    return sha


def is_allowed_repo(repo_url: str, allowed_prefixes: Sequence[str]) -> bool:
    if "://" in repo_url:
        return any("://" in p and repo_url.startswith(p) for p in allowed_prefixes)
    if not posixpath.isabs(repo_url):
        return False
    path = posixpath.normpath(repo_url)
    for prefix in allowed_prefixes:
        if "://" in prefix:
            continue
        root = posixpath.normpath(prefix)
        if path == root or path.startswith(root.rstrip("/") + "/"):
            return True
    return False


def is_due(schedule: Schedule, now: datetime) -> bool:
    return schedule.enabled and schedule.next_due_at <= now


def advance(schedule: Schedule, now: datetime) -> Schedule:
    return replace(schedule, next_due_at=now + timedelta(minutes=schedule.every_minutes))

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime

import pytest

from minici.domain.errors import ValidationError
from minici.domain.models import Project, Run, RunStatus, Schedule, Step, Trigger

SHA = "a" * 40
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize("name", ["", "My Project", "under_score", "-leading", "x" * 41])
def test_project_rejects_bad_names(name: str) -> None:
    with pytest.raises(ValidationError):
        Project(id=1, name=name, repo_url="/repos/x")


def test_project_accepts_slug_name() -> None:
    assert Project(id=1, name="my-project-2", repo_url="/repos/x").name == "my-project-2"


def test_project_is_immutable() -> None:
    project = Project(id=1, name="p", repo_url="/repos/x")
    with pytest.raises(FrozenInstanceError):
        project.name = "q"


@pytest.mark.parametrize(("argv", "timeout"), [((), 10.0), (("pytest",), 0.0), (("pytest",), -1.0)])
def test_step_rejects_empty_command_and_bad_timeout(argv: tuple[str, ...], timeout: float) -> None:
    with pytest.raises(ValidationError):
        Step(name="test", argv=argv, timeout_s=timeout)


@pytest.mark.parametrize("sha", ["abc123", "A" * 40, "g" * 40, "a" * 39])
def test_run_rejects_bad_commit(sha: str) -> None:
    with pytest.raises(ValidationError):
        Run(
            id=1,
            project_id=1,
            commit_sha=sha,
            trigger=Trigger.MANUAL,
            status=RunStatus.QUEUED,
            created_at=NOW,
        )


def test_runs_do_not_share_results() -> None:
    a = Run(1, 1, SHA, Trigger.MANUAL, RunStatus.QUEUED, NOW)
    b = Run(2, 1, SHA, Trigger.MANUAL, RunStatus.QUEUED, NOW)
    assert a.results == () and b.results == ()
    assert isinstance(a.results, tuple)


def test_finished_statuses() -> None:
    assert {s for s in RunStatus if s.is_finished} == {
        RunStatus.PASSED,
        RunStatus.FAILED,
        RunStatus.ERROR,
    }


def test_schedule_requires_positive_interval() -> None:
    with pytest.raises(ValidationError):
        Schedule(project_id=1, every_minutes=0, next_due_at=NOW)

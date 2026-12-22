from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from minici.adapters.memory_store import MemoryStorage
from minici.adapters.sqlite_store import SqliteStorage
from minici.domain.errors import NotFoundError, ValidationError
from minici.domain.models import (
    RunStatus,
    Schedule,
    Step,
    StepResult,
    StepStatus,
    Trigger,
)
from minici.ports import Storage

pytestmark = pytest.mark.integration

SHA = "c" * 40
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
STEPS = [
    Step("lint", ("ruff", "check", "."), 60),
    Step("test", ("pytest", "-q", "-k", "not slow"), 120),
]


@pytest.fixture(params=["memory", "sqlite"])
def storage(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Storage]:
    if request.param == "memory":
        yield MemoryStorage()
    else:
        yield SqliteStorage(tmp_path / "ci.sqlite3")


def test_project_round_trip_keeps_steps_in_order(storage: Storage) -> None:
    project = storage.add_project("demo", "/repos/demo", "main", STEPS)
    assert storage.get_project("demo") == project
    assert storage.get_project_by_id(project.id) == project
    assert storage.get_steps(project.id) == STEPS


def test_project_names_are_unique(storage: Storage) -> None:
    storage.add_project("demo", "/repos/demo", "main", STEPS)
    with pytest.raises(ValidationError, match="already exists"):
        storage.add_project("demo", "/repos/other", "main", STEPS)


def test_unknown_project_and_run_raise_not_found(storage: Storage) -> None:
    with pytest.raises(NotFoundError):
        storage.get_project("ghost")
    with pytest.raises(NotFoundError):
        storage.get_run(999)
    with pytest.raises(NotFoundError):
        storage.remove_project("ghost")


def test_run_with_results_round_trip(storage: Storage) -> None:
    project = storage.add_project("demo", "/repos/demo", "main", STEPS)
    run = storage.create_run(project.id, SHA, Trigger.MANUAL, NOW)
    assert run.status is RunStatus.QUEUED
    finished = replace(
        run,
        status=RunStatus.FAILED,
        started_at=NOW,
        finished_at=NOW + timedelta(seconds=7),
        results=(
            StepResult("lint", StepStatus.PASSED, 0, 1.5, "All checks passed!"),
            StepResult("test", StepStatus.FAILED, 1, 5.0, "1 failed"),
        ),
    )
    storage.save_run(finished)
    assert storage.get_run(run.id) == finished


def test_runs_are_listed_newest_first(storage: Storage) -> None:
    project = storage.add_project("demo", "/repos/demo", "main", STEPS)
    ids = [storage.create_run(project.id, SHA, Trigger.MANUAL, NOW).id for _ in range(3)]
    listed = storage.list_runs(project.id, limit=2)
    assert [r.id for r in listed] == [ids[2], ids[1]]


def test_removing_a_project_removes_its_runs_and_schedule(storage: Storage) -> None:
    project = storage.add_project("demo", "/repos/demo", "main", STEPS)
    run = storage.create_run(project.id, SHA, Trigger.MANUAL, NOW)
    storage.set_schedule(Schedule(project.id, 30, NOW))
    storage.remove_project("demo")
    with pytest.raises(NotFoundError):
        storage.get_run(run.id)
    assert storage.list_schedules() == []


def test_schedule_is_replaced_not_duplicated(storage: Storage) -> None:
    project = storage.add_project("demo", "/repos/demo", "main", STEPS)
    storage.set_schedule(Schedule(project.id, 30, NOW))
    storage.set_schedule(Schedule(project.id, 10, NOW + timedelta(minutes=10), enabled=False))
    assert storage.list_schedules() == [
        Schedule(project.id, 10, NOW + timedelta(minutes=10), enabled=False)
    ]


def test_sqlite_data_survives_reopening(tmp_path: Path) -> None:
    path = tmp_path / "ci.sqlite3"
    first = SqliteStorage(path)
    project = first.add_project("demo", "/repos/demo", "main", STEPS)
    run = first.create_run(project.id, SHA, Trigger.SCHEDULE, NOW)
    reopened = SqliteStorage(path)
    assert reopened.get_project("demo") == project
    assert reopened.get_steps(project.id) == STEPS
    assert reopened.get_run(run.id) == run

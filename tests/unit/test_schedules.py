import pytest

from minici.adapters.memory_store import MemoryStorage
from minici.domain.models import Step, Trigger
from minici.services.projects import ProjectService
from minici.services.runs import RunService
from minici.services.schedules import ScheduleService
from tests.fakes import FakeClock, FakeGit, FakeRunner

STEPS = [Step("test", ("pytest",), 60)]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def git() -> FakeGit:
    return FakeGit()


@pytest.fixture
def schedules(clock: FakeClock, git: FakeGit) -> ScheduleService:
    storage = MemoryStorage()
    projects = ProjectService(storage, ["/repos/"])
    projects.add("demo", "/repos/demo", "main", STEPS)
    projects.add("dev-only", "/repos/dev", "dev", STEPS)
    runs = RunService(storage, git, FakeRunner(), clock)
    return ScheduleService(storage, git, runs, clock)


def test_new_schedule_runs_on_the_first_tick(schedules: ScheduleService) -> None:
    schedules.set("demo", 30)
    [run] = schedules.tick()
    assert run.trigger is Trigger.SCHEDULE


def test_nothing_runs_before_the_interval_passes(
    schedules: ScheduleService, clock: FakeClock, git: FakeGit
) -> None:
    schedules.set("demo", 30)
    schedules.tick()
    git.head = "b" * 40
    git.commits.add(git.head)
    clock.advance(minutes=29)
    assert schedules.tick() == []
    clock.advance(minutes=1)
    assert len(schedules.tick()) == 1


def test_an_already_checked_commit_is_not_checked_again(
    schedules: ScheduleService, clock: FakeClock
) -> None:
    schedules.set("demo", 30)
    assert len(schedules.tick()) == 1
    clock.advance(minutes=30)
    assert schedules.tick() == []


def test_a_disabled_schedule_never_runs(schedules: ScheduleService, clock: FakeClock) -> None:
    schedules.set("demo", 30)
    schedules.disable("demo")
    clock.advance(hours=5)
    assert schedules.tick() == []


def test_one_broken_project_does_not_stop_the_others(schedules: ScheduleService) -> None:
    schedules.set("dev-only", 30)
    schedules.set("demo", 30)
    runs = schedules.tick()
    assert len(runs) == 1
    assert schedules.tick() == []


def test_missed_ticks_do_not_pile_up(
    schedules: ScheduleService, clock: FakeClock, git: FakeGit
) -> None:
    schedules.set("demo", 10)
    schedules.tick()
    clock.advance(hours=3)
    git.head = "c" * 40
    git.commits.add(git.head)
    assert len(schedules.tick()) == 1
    [(_, schedule)] = [item for item in schedules.all() if item[0].name == "demo"]
    assert (schedule.next_due_at - clock.now()).total_seconds() == 600

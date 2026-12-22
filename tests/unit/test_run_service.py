from pathlib import Path

import pytest

from minici.adapters.memory_store import MemoryStorage
from minici.domain.errors import GitError, NotFoundError, ValidationError
from minici.domain.models import RunStatus, Step, StepStatus, Trigger
from minici.services.projects import ProjectService
from minici.services.runs import RunService
from tests.fakes import FakeClock, FakeGit, FakeNotifier, FakeRunner, result

STEPS = [
    Step("lint", ("ruff", "check", "."), 60),
    Step("typecheck", ("mypy",), 60),
    Step("test", ("pytest", "-q"), 60),
]


@pytest.fixture
def storage() -> MemoryStorage:
    storage = MemoryStorage()
    ProjectService(storage, ["/repos/"]).add("demo", "/repos/demo", "main", STEPS)
    return storage


@pytest.fixture
def git() -> FakeGit:
    return FakeGit()


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def notifier() -> FakeNotifier:
    return FakeNotifier()


@pytest.fixture
def service(
    storage: MemoryStorage, git: FakeGit, runner: FakeRunner, notifier: FakeNotifier
) -> RunService:
    return RunService(storage, git, runner, FakeClock(), notifier)


def test_all_steps_pass(service: RunService, runner: FakeRunner, git: FakeGit) -> None:
    run = service.trigger("demo")
    assert run.status is RunStatus.PASSED
    assert run.commit_sha == git.head
    assert [r.step_name for r in run.results] == ["lint", "typecheck", "test"]
    assert runner.calls == [step.argv for step in STEPS]


def test_failure_skips_the_remaining_steps(service: RunService, runner: FakeRunner) -> None:
    runner.outcomes["mypy"] = result(StepStatus.FAILED, 1, "error: bad type")
    run = service.trigger("demo")
    assert run.status is RunStatus.FAILED
    assert [r.status for r in run.results] == [
        StepStatus.PASSED,
        StepStatus.FAILED,
        StepStatus.SKIPPED,
    ]
    assert ("pytest", "-q") not in runner.calls


def test_timeout_fails_the_run(service: RunService, runner: FakeRunner) -> None:
    runner.outcomes["pytest"] = result(StepStatus.TIMEOUT)
    assert service.trigger("demo").status is RunStatus.FAILED


def test_single_step_run(service: RunService, runner: FakeRunner) -> None:
    run = service.trigger("demo", only_step="test")
    assert run.only_step == "test"
    assert [r.step_name for r in run.results] == ["test"]
    assert runner.calls == [("pytest", "-q")]


def test_clone_failure_is_an_error_run_and_is_saved(
    service: RunService, git: FakeGit, storage: MemoryStorage
) -> None:
    git.fail_clone = True
    run = service.trigger("demo")
    assert run.status is RunStatus.ERROR
    assert run.error_message is not None and "clone failed" in run.error_message
    assert storage.get_run(run.id) == run


def test_unknown_commit_is_an_error_run(service: RunService) -> None:
    run = service.trigger("demo", commit_sha="f" * 40)
    assert run.status is RunStatus.ERROR
    assert run.error_message is not None and "not found" in run.error_message


def test_a_crash_inside_a_run_does_not_escape(
    service: RunService, runner: FakeRunner, storage: MemoryStorage
) -> None:
    runner.crash_on = "mypy"
    run = service.trigger("demo")
    assert run.status is RunStatus.ERROR
    assert run.error_message == "internal error, see the logs"
    assert storage.get_run(run.id).status is RunStatus.ERROR
    assert service.trigger("demo", only_step="lint").status is RunStatus.PASSED


def test_both_versions_stay_in_history(
    service: RunService, git: FakeGit, runner: FakeRunner
) -> None:
    runner.outcomes["pytest"] = result(StepStatus.FAILED, 1)
    first = service.trigger("demo")
    git.head = "b" * 40
    git.commits.add(git.head)
    runner.outcomes.clear()
    second = service.trigger("demo")
    history = service.history("demo")
    assert [(r.id, r.status) for r in history] == [
        (second.id, RunStatus.PASSED),
        (first.id, RunStatus.FAILED),
    ]
    assert [r.commit_sha for r in history] == ["b" * 40, "a" * 40]


def test_each_run_gets_its_own_workspace_which_is_removed(
    service: RunService, git: FakeGit
) -> None:
    service.trigger("demo")
    service.trigger("demo")
    first, second = (dest for _, dest in git.checkouts)
    assert first != second
    assert not first.exists() and not second.exists()


def test_notification_is_sent_and_its_failure_is_harmless(
    service: RunService, notifier: FakeNotifier
) -> None:
    run = service.trigger("demo")
    assert notifier.sent == [("demo", run.id)]
    notifier.broken = True
    assert service.trigger("demo").status is RunStatus.PASSED


def test_errors_before_a_run_exists_reach_the_caller(service: RunService) -> None:
    with pytest.raises(NotFoundError):
        service.trigger("ghost")
    with pytest.raises(ValidationError):
        service.trigger("demo", only_step="deploy")
    with pytest.raises(ValidationError):
        service.trigger("demo", commit_sha="abc")


def test_unknown_branch_reaches_the_caller(storage: MemoryStorage, service: RunService) -> None:
    ProjectService(storage, ["/repos/"]).add("dev-only", "/repos/x", "dev", STEPS)
    with pytest.raises(GitError):
        service.trigger("dev-only")


def test_scheduled_trigger_is_recorded(service: RunService) -> None:
    assert service.trigger("demo", trigger=Trigger.SCHEDULE).trigger is Trigger.SCHEDULE


def test_project_service_rejects_untrusted_repos_and_duplicate_steps(tmp_path: Path) -> None:
    projects = ProjectService(MemoryStorage(), ["/repos/"])
    with pytest.raises(ValidationError, match="not allowed"):
        projects.add("x", "/etc/secret-repo")
    with pytest.raises(ValidationError, match="unique"):
        projects.add("x", "/repos/x", steps=[STEPS[0], STEPS[0]])
    with pytest.raises(ValidationError, match="invalid project name"):
        projects.add("Bad Name", "/repos/x")
    assert projects.all() == []


def test_progress_yields_every_state_of_the_run(service: RunService) -> None:
    states = list(service.progress("demo"))
    assert [s.status for s in states] == [
        RunStatus.QUEUED,
        RunStatus.RUNNING,
        RunStatus.RUNNING,
        RunStatus.RUNNING,
        RunStatus.RUNNING,
        RunStatus.PASSED,
    ]
    assert [len(s.results) for s in states] == [0, 0, 1, 2, 3, 3]


def test_progress_is_lazy_and_raises_on_first_next(service: RunService, runner: FakeRunner) -> None:
    states = service.progress("ghost")
    assert runner.calls == []
    with pytest.raises(NotFoundError):
        next(states)


def test_progress_shows_skipped_steps_with_the_failure(
    service: RunService, runner: FakeRunner
) -> None:
    runner.outcomes["ruff"] = result(StepStatus.FAILED, 1)
    states = list(service.progress("demo"))
    assert [r.status for r in states[2].results] == [
        StepStatus.FAILED,
        StepStatus.SKIPPED,
        StepStatus.SKIPPED,
    ]
    assert states[-1].status is RunStatus.FAILED


def test_home_relative_paths_are_expanded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", "/home/ci")
    projects = ProjectService(MemoryStorage(), ["/home/ci/code/"])
    assert projects.add("mine", "~/code/mine").repo_url == "/home/ci/code/mine"

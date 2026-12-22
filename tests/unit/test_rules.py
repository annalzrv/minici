from datetime import UTC, datetime, timedelta

import pytest

from minici.domain.errors import InvalidTransitionError, ValidationError
from minici.domain.models import Run, RunStatus, Step, StepResult, StepStatus, Trigger
from minici.domain.rules import (
    fail_run,
    finish_run,
    is_allowed_repo,
    record_result,
    run_status,
    select_steps,
    start_run,
    validate_commit,
)


def results(*statuses: StepStatus) -> list[StepResult]:
    return [
        StepResult(step_name=f"step-{i}", status=s, exit_code=None, duration_s=0.0, output="")
        for i, s in enumerate(statuses)
    ]


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ((StepStatus.PASSED,), RunStatus.PASSED),
        ((StepStatus.PASSED, StepStatus.PASSED, StepStatus.PASSED), RunStatus.PASSED),
        ((StepStatus.PASSED, StepStatus.FAILED, StepStatus.SKIPPED), RunStatus.FAILED),
        ((StepStatus.TIMEOUT, StepStatus.SKIPPED), RunStatus.FAILED),
        ((StepStatus.PASSED, StepStatus.ERROR), RunStatus.ERROR),
        ((StepStatus.FAILED, StepStatus.ERROR), RunStatus.ERROR),
        ((StepStatus.SKIPPED,), RunStatus.ERROR),
    ],
)
def test_run_status(statuses: tuple[StepStatus, ...], expected: RunStatus) -> None:
    assert run_status(results(*statuses)) is expected


def test_empty_run_is_an_error_not_a_pass() -> None:
    assert run_status([]) is RunStatus.ERROR


SHA = "b" * 40
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def queued_run() -> Run:
    return Run(1, 1, SHA, Trigger.MANUAL, RunStatus.QUEUED, NOW)


def test_run_goes_from_queued_to_running_to_finished() -> None:
    run = start_run(queued_run(), NOW)
    run = record_result(run, StepResult("test", StepStatus.PASSED, 0, 1.0, ""))
    run = finish_run(run, NOW + timedelta(seconds=1))
    assert run.status is RunStatus.PASSED
    assert run.started_at == NOW
    assert run.finished_at == NOW + timedelta(seconds=1)


def test_a_finished_run_cannot_change() -> None:
    run = finish_run(start_run(queued_run(), NOW), NOW)
    with pytest.raises(InvalidTransitionError):
        start_run(run, NOW)
    with pytest.raises(InvalidTransitionError):
        fail_run(run, "late failure", NOW)
    with pytest.raises(InvalidTransitionError):
        record_result(run, StepResult("x", StepStatus.PASSED, 0, 0.0, ""))


def test_a_queued_run_can_fail_before_starting() -> None:
    run = fail_run(queued_run(), "clone failed", NOW)
    assert run.status is RunStatus.ERROR
    assert run.error_message == "clone failed"
    assert run.started_at == NOW


def test_recording_results_does_not_touch_the_original_run() -> None:
    running = start_run(queued_run(), NOW)
    updated = record_result(running, StepResult("lint", StepStatus.PASSED, 0, 1.0, ""))
    assert running.results == ()
    assert len(updated.results) == 1


STEPS = [Step("lint", ("ruff",), 10), Step("test", ("pytest",), 10)]


def test_select_steps_returns_all_or_the_named_one() -> None:
    assert select_steps(STEPS, None) == STEPS
    assert select_steps(STEPS, "test") == [STEPS[1]]


def test_select_unknown_step_lists_the_real_ones() -> None:
    with pytest.raises(ValidationError, match="steps are: lint, test"):
        select_steps(STEPS, "deploy")


def test_project_without_steps_cannot_run() -> None:
    with pytest.raises(ValidationError):
        select_steps([], None)


def test_validate_commit_normalises_case_and_rejects_short_hashes() -> None:
    assert validate_commit("A" * 40) == "a" * 40
    with pytest.raises(ValidationError):
        validate_commit("abc123")


ALLOWED = ["/Users/anna/repos/", "https://github.com/annalzrv/"]


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("/Users/anna/repos/minici", True),
        ("/Users/anna/repos", True),
        ("/Users/anna/repos/../secrets", False),
        ("/Users/anna/repos-evil/x", False),
        ("relative/path", False),
        ("https://github.com/annalzrv/minici.git", True),
        ("https://github.com/someone-else/x.git", False),
        ("https://evil.com/https://github.com/annalzrv/", False),
    ],
)
def test_repo_allowlist(url: str, allowed: bool) -> None:
    assert is_allowed_repo(url, ALLOWED) is allowed

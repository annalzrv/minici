import pytest

from minici.domain.models import RunStatus, StepResult, StepStatus
from minici.domain.rules import run_status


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

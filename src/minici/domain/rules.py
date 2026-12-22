from __future__ import annotations

from collections.abc import Sequence

from minici.domain.models import RunStatus, StepResult, StepStatus


def run_status(results: Sequence[StepResult]) -> RunStatus:
    statuses = {result.status for result in results}
    if not statuses or StepStatus.ERROR in statuses:
        return RunStatus.ERROR
    if statuses & {StepStatus.FAILED, StepStatus.TIMEOUT}:
        return RunStatus.FAILED
    if statuses == {StepStatus.PASSED}:
        return RunStatus.PASSED
    return RunStatus.ERROR

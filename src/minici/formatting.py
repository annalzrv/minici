from __future__ import annotations

from minici.domain.models import Run, RunStatus, StepStatus

RUN_ICONS = {
    RunStatus.QUEUED: "…",
    RunStatus.RUNNING: "▶",
    RunStatus.PASSED: "✅",
    RunStatus.FAILED: "❌",
    RunStatus.ERROR: "⚠️",
}

STEP_ICONS = {
    StepStatus.PASSED: "✅",
    StepStatus.FAILED: "❌",
    StepStatus.TIMEOUT: "⏱",
    StepStatus.ERROR: "⚠️",
    StepStatus.SKIPPED: "·",
}


def duration(run: Run) -> str:
    if run.started_at is None or run.finished_at is None:
        return "-"
    return f"{(run.finished_at - run.started_at).total_seconds():.1f}s"


def run_line(run: Run) -> str:
    scope = f" [{run.only_step}]" if run.only_step else ""
    when = run.created_at.strftime("%Y-%m-%d %H:%M")
    return (
        f"#{run.id} {RUN_ICONS[run.status]} {run.status:<7} {run.commit_sha[:10]} "
        f"{when} {run.trigger}{scope} {duration(run)}"
    )


def run_summary(project_name: str, run: Run) -> str:
    lines = [
        f"{RUN_ICONS[run.status]} {project_name} #{run.id} {run.status} at {run.commit_sha[:10]}"
    ]
    for result in run.results:
        code = "" if result.exit_code is None else f" (exit {result.exit_code})"
        lines.append(
            f"  {STEP_ICONS[result.status]} {result.step_name:<10} {result.status:<7}"
            f" {result.duration_s:6.1f}s{code}"
        )
    if run.error_message:
        lines.append(f"  {run.error_message}")
    lines.append(f"  total {duration(run)}")
    return "\n".join(lines)


def tail(text: str, lines: int) -> str:
    return "\n".join(text.rstrip().splitlines()[-lines:])

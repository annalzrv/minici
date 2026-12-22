from __future__ import annotations

from minici.domain.models import Run, StepResult


def duration(run: Run) -> str:
    if run.started_at is None or run.finished_at is None:
        return "-"
    return f"{(run.finished_at - run.started_at).total_seconds():.1f}s"


def run_line(run: Run) -> str:
    scope = f" [{run.only_step}]" if run.only_step else ""
    when = run.created_at.strftime("%Y-%m-%d %H:%M")
    return (
        f"#{run.id:<4} {run.status:<7} {run.commit_sha[:10]}  {when}  "
        f"{run.trigger:<8} {duration(run):>6}{scope}"
    )


def step_line(result: StepResult, width: int) -> str:
    code = "" if result.exit_code is None else f"  exit {result.exit_code}"
    return f"  {result.step_name:<{width}}  {result.status:<7} {result.duration_s:6.1f}s{code}"


def run_summary(project_name: str, run: Run) -> str:
    lines = [f"{project_name} #{run.id} {run.status.upper()} at {run.commit_sha[:10]}"]
    width = max((len(r.step_name) for r in run.results), default=0)
    lines.extend(step_line(result, width) for result in run.results)
    if run.error_message:
        lines.append(f"  {run.error_message}")
    lines.append(f"  total {duration(run)}")
    return "\n".join(lines)


def tail(text: str, lines: int) -> str:
    return "\n".join(text.rstrip().splitlines()[-lines:])

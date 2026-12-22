from __future__ import annotations

import logging
import tempfile
from collections.abc import Iterator, Sequence
from pathlib import Path

from minici.domain.errors import GitError
from minici.domain.models import Project, Run, Step, StepResult, StepStatus, Trigger
from minici.domain.rules import (
    fail_run,
    finish_run,
    record_result,
    select_steps,
    skipped,
    start_run,
    validate_commit,
)
from minici.ports import Clock, CommandRunner, GitClient, Notifier, Storage

log = logging.getLogger(__name__)


class RunService:
    def __init__(
        self,
        storage: Storage,
        git: GitClient,
        runner: CommandRunner,
        clock: Clock,
        notifier: Notifier | None = None,
        workspace_root: Path | None = None,
    ):
        self.storage = storage
        self.git = git
        self.runner = runner
        self.clock = clock
        self.notifier = notifier
        self.workspace_root = workspace_root

    def trigger(
        self,
        project_name: str,
        commit_sha: str | None = None,
        only_step: str | None = None,
        trigger: Trigger = Trigger.MANUAL,
    ) -> Run:
        *_, last = self.progress(project_name, commit_sha, only_step, trigger)
        return last

    def progress(
        self,
        project_name: str,
        commit_sha: str | None = None,
        only_step: str | None = None,
        trigger: Trigger = Trigger.MANUAL,
    ) -> Iterator[Run]:
        """Yield the run after every change; consume it to the end, the last one is finished."""
        project = self.storage.get_project(project_name)
        steps = select_steps(self.storage.get_steps(project.id), only_step)
        if commit_sha is None:
            sha = self.git.resolve_branch(project.repo_url, project.branch)
        else:
            sha = validate_commit(commit_sha)
        run = self.storage.create_run(project.id, sha, trigger, self.clock.now(), only_step)
        log.info("run %d queued: %s at %s", run.id, project.name, sha[:12])
        yield run
        yield from self._execute(project, run, steps)

    def _execute(self, project: Project, run: Run, steps: Sequence[Step]) -> Iterator[Run]:
        try:
            run = start_run(run, self.clock.now())
            self.storage.save_run(run)
            yield run
            with tempfile.TemporaryDirectory(prefix="minici-", dir=self.workspace_root) as tmp:
                workdir = Path(tmp) / "repo"
                self.git.checkout(project.repo_url, run.commit_sha, workdir)
                for state in self._run_steps(run, steps, workdir):
                    run = state
                    yield run
            run = finish_run(run, self.clock.now())
        except GitError as exc:
            log.warning("run %d: %s", run.id, exc)
            run = fail_run(run, str(exc), self.clock.now())
        except Exception:
            log.exception("run %d crashed", run.id)
            run = fail_run(run, "internal error, see the logs", self.clock.now())
        self.storage.save_run(run)
        log.info("run %d finished: %s", run.id, run.status)
        self._notify(project, run)
        yield run

    def _run_steps(self, run: Run, steps: Sequence[Step], workdir: Path) -> Iterator[Run]:
        for index, step in enumerate(steps):
            log.info("run %d: step %s", run.id, step.name)
            outcome = self.runner.run(step.argv, workdir, step.timeout_s)
            result = StepResult(
                step.name, outcome.status, outcome.exit_code, outcome.duration_s, outcome.output
            )
            run = record_result(run, result)
            self.storage.save_run(run)
            if result.status is not StepStatus.PASSED:
                for rest in steps[index + 1 :]:
                    run = record_result(run, skipped(rest))
                yield run
                return
            yield run

    def _notify(self, project: Project, run: Run) -> None:
        if self.notifier is None:
            return
        try:
            self.notifier.run_finished(project, run)
        except Exception:
            log.exception("could not send the notification for run %d", run.id)

    def get(self, run_id: int) -> Run:
        return self.storage.get_run(run_id)

    def history(self, project_name: str, limit: int = 20) -> list[Run]:
        project = self.storage.get_project(project_name)
        return self.storage.list_runs(project.id, limit)

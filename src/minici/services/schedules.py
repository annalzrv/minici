from __future__ import annotations

import logging
from dataclasses import replace

from minici.domain.errors import MiniCIError
from minici.domain.models import Project, Run, Schedule, Trigger
from minici.domain.rules import advance, is_due
from minici.ports import Clock, GitClient, Storage
from minici.services.runs import RunService

log = logging.getLogger(__name__)


class ScheduleService:
    def __init__(self, storage: Storage, git: GitClient, runs: RunService, clock: Clock):
        self.storage = storage
        self.git = git
        self.runs = runs
        self.clock = clock

    def set(self, project_name: str, every_minutes: int) -> Schedule:
        project = self.storage.get_project(project_name)
        schedule = Schedule(project.id, every_minutes, self.clock.now())
        self.storage.set_schedule(schedule)
        return schedule

    def disable(self, project_name: str) -> None:
        project = self.storage.get_project(project_name)
        schedule = self.storage.get_schedule(project.id)
        if schedule is not None:
            self.storage.set_schedule(replace(schedule, enabled=False))

    def all(self) -> list[tuple[Project, Schedule]]:
        return [
            (self.storage.get_project_by_id(s.project_id), s) for s in self.storage.list_schedules()
        ]

    def tick(self) -> list[Run]:
        now = self.clock.now()
        started = []
        for schedule in self.storage.list_schedules():
            if not is_due(schedule, now):
                continue
            self.storage.set_schedule(advance(schedule, now))
            project = self.storage.get_project_by_id(schedule.project_id)
            try:
                run = self._run_if_changed(project)
            except MiniCIError as exc:
                log.warning("scheduled check of %s skipped: %s", project.name, exc)
                continue
            if run is not None:
                started.append(run)
        return started

    def _run_if_changed(self, project: Project) -> Run | None:
        head = self.git.resolve_branch(project.repo_url, project.branch)
        latest = self.storage.list_runs(project.id, limit=1)
        if latest and latest[0].commit_sha == head and latest[0].only_step is None:
            log.info("%s: %s already checked, nothing to do", project.name, head[:12])
            return None
        return self.runs.trigger(project.name, commit_sha=head, trigger=Trigger.SCHEDULE)

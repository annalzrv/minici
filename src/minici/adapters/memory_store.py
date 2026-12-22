from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime

from minici.domain.errors import NotFoundError, ValidationError
from minici.domain.models import Project, Run, RunStatus, Schedule, Step, Trigger


class MemoryStorage:
    def __init__(self) -> None:
        self._projects: dict[int, Project] = {}
        self._steps: dict[int, tuple[Step, ...]] = {}
        self._runs: dict[int, Run] = {}
        self._schedules: dict[int, Schedule] = {}
        self._project_ids = itertools.count(1)
        self._run_ids = itertools.count(1)

    def add_project(self, name: str, repo_url: str, branch: str, steps: Sequence[Step]) -> Project:
        if any(p.name == name for p in self._projects.values()):
            raise ValidationError(f"project {name!r} already exists")
        project = Project(next(self._project_ids), name, repo_url, branch)
        self._projects[project.id] = project
        self._steps[project.id] = tuple(steps)
        return project

    def get_project(self, name: str) -> Project:
        for project in self._projects.values():
            if project.name == name:
                return project
        raise NotFoundError(f"no project named {name!r}")

    def get_project_by_id(self, project_id: int) -> Project:
        try:
            return self._projects[project_id]
        except KeyError:
            raise NotFoundError(f"no project with id {project_id}") from None

    def list_projects(self) -> list[Project]:
        return sorted(self._projects.values(), key=lambda p: p.name)

    def remove_project(self, name: str) -> None:
        project = self.get_project(name)
        del self._projects[project.id]
        del self._steps[project.id]
        self._schedules.pop(project.id, None)
        self._runs = {i: r for i, r in self._runs.items() if r.project_id != project.id}

    def get_steps(self, project_id: int) -> list[Step]:
        return list(self._steps.get(project_id, ()))

    def create_run(
        self,
        project_id: int,
        commit_sha: str,
        trigger: Trigger,
        created_at: datetime,
        only_step: str | None = None,
    ) -> Run:
        self.get_project_by_id(project_id)
        run = Run(
            next(self._run_ids),
            project_id,
            commit_sha,
            trigger,
            RunStatus.QUEUED,
            created_at,
            only_step,
        )
        self._runs[run.id] = run
        return run

    def save_run(self, run: Run) -> None:
        if run.id not in self._runs:
            raise NotFoundError(f"no run with id {run.id}")
        self._runs[run.id] = run

    def get_run(self, run_id: int) -> Run:
        try:
            return self._runs[run_id]
        except KeyError:
            raise NotFoundError(f"no run with id {run_id}") from None

    def list_runs(self, project_id: int, limit: int = 20) -> list[Run]:
        runs = [r for r in self._runs.values() if r.project_id == project_id]
        return sorted(runs, key=lambda r: r.id, reverse=True)[:limit]

    def set_schedule(self, schedule: Schedule) -> None:
        self.get_project_by_id(schedule.project_id)
        self._schedules[schedule.project_id] = replace(schedule)

    def get_schedule(self, project_id: int) -> Schedule | None:
        return self._schedules.get(project_id)

    def list_schedules(self) -> list[Schedule]:
        return [self._schedules[k] for k in sorted(self._schedules)]

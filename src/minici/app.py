from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from minici.adapters.clock import SystemClock
from minici.adapters.git import SubprocessGit
from minici.adapters.runner import SubprocessRunner
from minici.adapters.sqlite_store import SqliteStorage
from minici.config import Settings
from minici.ports import Notifier
from minici.services.projects import ProjectService
from minici.services.runs import RunService
from minici.services.schedules import ScheduleService


@dataclass(frozen=True)
class App:
    settings: Settings
    projects: ProjectService
    runs: RunService
    schedules: ScheduleService

    @property
    def demo_dir(self) -> Path:
        return demo_dir(self.settings)


def demo_dir(settings: Settings) -> Path:
    return (settings.db_path.parent / "demo-repos").resolve()


def build_app(settings: Settings, notifier: Notifier | None = None) -> App:
    storage = SqliteStorage(settings.db_path)
    git = SubprocessGit()
    clock = SystemClock()
    allowed = (*settings.allowed_repo_prefixes, f"{demo_dir(settings)}/")
    runs = RunService(storage, git, SubprocessRunner(), clock, notifier)
    return App(
        settings=settings,
        projects=ProjectService(storage, allowed),
        runs=runs,
        schedules=ScheduleService(storage, git, runs, clock),
    )

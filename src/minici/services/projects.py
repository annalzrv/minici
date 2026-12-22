from __future__ import annotations

import os
from collections.abc import Sequence

from minici.domain.errors import ValidationError
from minici.domain.models import Project, Step
from minici.domain.rules import is_allowed_repo
from minici.ports import Storage

DEFAULT_STEPS = (
    Step("lint", ("uv", "run", "ruff", "check", "."), 120),
    Step("typecheck", ("uv", "run", "mypy"), 180),
    Step("test", ("uv", "run", "pytest", "-q"), 300),
)


class ProjectService:
    def __init__(self, storage: Storage, allowed_repo_prefixes: Sequence[str]):
        self.storage = storage
        self.allowed_repo_prefixes = tuple(allowed_repo_prefixes)

    def add(
        self, name: str, repo_url: str, branch: str = "main", steps: Sequence[Step] = DEFAULT_STEPS
    ) -> Project:
        if "://" not in repo_url:
            repo_url = os.path.expanduser(repo_url)
        if not is_allowed_repo(repo_url, self.allowed_repo_prefixes):
            raise ValidationError(
                f"repository {repo_url!r} is not allowed; add its prefix to MINICI_ALLOWED_REPOS"
            )
        if len({step.name for step in steps}) != len(steps):
            raise ValidationError("step names must be unique")
        return self.storage.add_project(name, repo_url, branch, steps)

    def get(self, name: str) -> Project:
        return self.storage.get_project(name)

    def get_by_id(self, project_id: int) -> Project:
        return self.storage.get_project_by_id(project_id)

    def steps(self, name: str) -> list[Step]:
        return self.storage.get_steps(self.get(name).id)

    def all(self) -> list[Project]:
        return self.storage.list_projects()

    def remove(self, name: str) -> None:
        self.storage.remove_project(name)

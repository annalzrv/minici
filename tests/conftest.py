import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass
class SampleRepo:
    path: Path

    @property
    def url(self) -> str:
        return str(self.path)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
            cwd=self.path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, files: dict[str, str], message: str = "change") -> str:
        for name, content in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", message)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def sample_repo(tmp_path: Path) -> SampleRepo:
    path = tmp_path / "sample-repo"
    path.mkdir()
    repo = SampleRepo(path)
    repo.git("init", "--quiet", "-b", "main")
    return repo

from pathlib import Path

import pytest

from minici.adapters.git import SubprocessGit
from minici.domain.errors import GitError
from tests.conftest import SampleRepo

pytestmark = pytest.mark.integration


@pytest.fixture
def git() -> SubprocessGit:
    return SubprocessGit(timeout_s=30)


def test_resolve_branch_returns_latest_commit(git: SubprocessGit, sample_repo: SampleRepo) -> None:
    sample_repo.commit({"a.txt": "1"})
    latest = sample_repo.commit({"a.txt": "2"})
    assert git.resolve_branch(sample_repo.url, "main") == latest


def test_unknown_branch_is_an_error(git: SubprocessGit, sample_repo: SampleRepo) -> None:
    sample_repo.commit({"a.txt": "1"})
    with pytest.raises(GitError, match="branch 'dev' not found"):
        git.resolve_branch(sample_repo.url, "dev")


def test_missing_repository_is_an_error(git: SubprocessGit, tmp_path: Path) -> None:
    with pytest.raises(GitError):
        git.resolve_branch(str(tmp_path / "nope"), "main")


def test_checkout_gives_files_of_that_exact_commit(
    git: SubprocessGit, sample_repo: SampleRepo, tmp_path: Path
) -> None:
    first = sample_repo.commit({"a.txt": "old"})
    sample_repo.commit({"a.txt": "new", "b.txt": "added later"})
    dest = tmp_path / "work"
    git.checkout(sample_repo.url, first, dest)
    assert (dest / "a.txt").read_text() == "old"
    assert not (dest / "b.txt").exists()


def test_checkout_of_unknown_commit_is_an_error(
    git: SubprocessGit, sample_repo: SampleRepo, tmp_path: Path
) -> None:
    sample_repo.commit({"a.txt": "1"})
    with pytest.raises(GitError, match="not found"):
        git.checkout(sample_repo.url, "f" * 40, tmp_path / "work")


def test_url_cannot_be_read_as_an_option(git: SubprocessGit, tmp_path: Path) -> None:
    with pytest.raises(GitError):
        git.resolve_branch("--upload-pack=touch pwned", "main")
    assert not Path("pwned").exists()

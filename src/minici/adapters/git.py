from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from minici.adapters.runner import minimal_env
from minici.domain.errors import GitError

log = logging.getLogger(__name__)


class SubprocessGit:
    def __init__(self, timeout_s: float = 120):
        self.timeout_s = timeout_s
        self.env = minimal_env(os.environ) | {"GIT_TERMINAL_PROMPT": "0"}

    def resolve_branch(self, repo_url: str, branch: str) -> str:
        output = self._git("ls-remote", "--heads", "--", repo_url, f"refs/heads/{branch}")
        line = output.strip()
        if not line:
            raise GitError(f"branch {branch!r} not found in {repo_url}")
        return line.split()[0]

    def checkout(self, repo_url: str, commit_sha: str, dest: Path) -> None:
        self._git("clone", "--quiet", "--no-checkout", "--", repo_url, str(dest))
        try:
            self._git(
                "-C", str(dest), "rev-parse", "--verify", "--quiet", f"{commit_sha}^{{commit}}"
            )
        except GitError:
            raise GitError(f"commit {commit_sha} not found in {repo_url}") from None
        self._git("-C", str(dest), "checkout", "--quiet", "--detach", commit_sha)

    def _git(self, *args: str) -> str:
        log.debug("git %s", " ".join(args))
        try:
            completed = subprocess.run(
                ["git", *args],
                env=self.env,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
            )
        except subprocess.TimeoutExpired:
            raise GitError(f"git {args[0]} timed out after {self.timeout_s:.0f}s") from None
        except OSError as exc:
            raise GitError(f"cannot run git: {exc.strerror}") from None
        if completed.returncode != 0:
            message = completed.stderr.strip().splitlines()
            raise GitError(f"git {args[0]} failed: {message[-1] if message else 'no output'}")
        return completed.stdout

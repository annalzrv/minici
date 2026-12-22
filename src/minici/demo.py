from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from minici.adapters.runner import minimal_env
from minici.domain.models import Step

CALC_BUGGY = """def add(a, b):
    return a + b


def divide(a, b):
    return a * b
"""

CALC_FIXED = """def add(a, b):
    return a + b


def divide(a, b):
    if b == 0:
        raise ZeroDivisionError("cannot divide by zero")
    return a / b
"""

TESTS = """import unittest

from calc import add, divide


class CalcTest(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_divide(self):
        self.assertEqual(divide(6, 3), 2)

    def test_divide_by_zero(self):
        with self.assertRaises(ZeroDivisionError):
            divide(1, 0)


if __name__ == "__main__":
    unittest.main()
"""

DEMO_STEPS = (
    Step("compile", (sys.executable, "-m", "compileall", "-q", "."), 60),
    Step("test", (sys.executable, "-m", "unittest", "-v"), 60),
)


FIXED_DATE = "2026-12-01T12:00:00+00:00"


def _git(repo: Path, *args: str) -> str:
    env = {
        **minimal_env(os.environ),
        "GIT_AUTHOR_DATE": FIXED_DATE,
        "GIT_COMMITTER_DATE": FIXED_DATE,
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    return subprocess.run(
        ["git", "-c", "user.name=Mini CI demo", "-c", "user.email=demo@minici.local", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, content in files.items():
        (repo / name).write_text(content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "--quiet", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def create_demo_repo(path: Path) -> tuple[str, str]:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    _git(path, "init", "--quiet", "-b", "main")
    buggy = _commit(path, {"calc.py": CALC_BUGGY, "test_calc.py": TESTS}, "Add calculator")
    fixed = _commit(path, {"calc.py": CALC_FIXED}, "Fix divide")
    return buggy, fixed

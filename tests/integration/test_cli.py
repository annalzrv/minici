import subprocess
from pathlib import Path

import pytest

from minici.cli import main

pytestmark = pytest.mark.integration


class Cli:
    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        self.env = {
            "MINICI_DB": str(tmp_path / "data" / "ci.sqlite3"),
            "MINICI_ALLOWED_REPOS": f"{tmp_path}/repos/",
        }
        self.capsys = capsys
        self.data = tmp_path / "data"

    def __call__(self, *argv: str) -> tuple[int, str, str]:
        code = main(list(argv), self.env)
        captured = self.capsys.readouterr()
        return code, captured.out, captured.err

    def demo_commits(self) -> tuple[str, str]:
        repo = self.data / "demo-repos" / "calculator"
        log = subprocess.run(
            ["git", "-C", str(repo), "log", "--format=%H", "--reverse"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        return log[0], log[1]


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(tmp_path, capsys)


def test_demo_workflow_failed_then_fixed_with_history(cli: Cli) -> None:
    assert cli("demo")[0] == 0
    buggy, fixed = cli.demo_commits()

    code, out, _ = cli("check", "run", "demo", "--commit", buggy)
    assert code == 1
    assert "failed" in out and "test" in out

    code, out, _ = cli("check", "run", "demo")
    assert code == 0
    assert f"Checking demo #2 at {fixed[:10]}" in out
    assert out.strip().splitlines()[-1].startswith("PASSED in ")

    code, out, _ = cli("run", "list", "demo")
    lines = out.strip().splitlines()
    assert lines[0].startswith("#2    passed")
    assert lines[1].startswith("#1    failed")

    code, out, _ = cli("run", "logs", "1", "--step", "test")
    assert "ZeroDivisionError not raised" in out


def test_data_survives_a_restart(
    cli: Cli, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli("demo")
    cli("check", "run", "demo")
    restarted = Cli(tmp_path, capsys)
    code, out, _ = restarted("run", "show", "1")
    assert code == 0
    assert "demo #1 PASSED" in out


def test_errors_go_to_stderr_with_a_non_zero_exit(cli: Cli) -> None:
    cli("demo")
    code, out, err = cli("check", "run", "demo", "--step", "deploy")
    assert code == 1
    assert out == ""
    assert "error: no step named 'deploy'; steps are: compile, test" in err

    code, _, err = cli("check", "run", "ghost")
    assert code == 1 and "no project named 'ghost'" in err

    code, _, err = cli("run", "show", "999")
    assert code == 1 and "no run with id 999" in err


def test_untrusted_repository_is_rejected(cli: Cli) -> None:
    code, _, err = cli("project", "add", "evil", "/etc/somewhere")
    assert code == 1
    assert "not allowed" in err


def test_project_with_custom_steps(cli: Cli, tmp_path: Path) -> None:
    repo = tmp_path / "repos" / "mine"
    repo.mkdir(parents=True)
    code, _, _ = cli(
        "project",
        "add",
        "mine",
        str(repo),
        "--step",
        "lint=ruff check .",
        "--step",
        "test=pytest -q",
    )
    assert code == 0
    code, out, _ = cli("project", "show", "mine")
    assert "lint" in out and "ruff check ." in out and "pytest -q" in out


def test_bad_step_syntax_is_explained(cli: Cli, tmp_path: Path) -> None:
    code, _, err = cli("project", "add", "mine", str(tmp_path / "repos" / "x"), "--step", "lint")
    assert code == 1
    assert "expected NAME=COMMAND" in err


def test_argparse_rejects_bad_arguments(cli: Cli) -> None:
    with pytest.raises(SystemExit) as exc:
        cli("schedule", "set", "demo", "--every", "0")
    assert exc.value.code == 2


def test_scheduler_checks_only_new_commits(cli: Cli) -> None:
    cli("demo")
    cli("schedule", "set", "demo", "--every", "30")
    code, out, _ = cli("scheduler", "--once")
    assert code == 0
    assert "demo #1" in out and "schedule" in out

    code, out, _ = cli("scheduler", "--once")
    assert "Nothing to run" in out

    code, out, _ = cli("schedule", "list")
    assert "demo" in out and "every 30 min" in out


def test_bot_refuses_to_start_without_configuration(cli: Cli) -> None:
    code, _, err = cli("bot")
    assert code == 1
    assert "TELEGRAM_BOT_TOKEN is not set" in err


def test_demo_commits_are_the_same_every_time(cli: Cli) -> None:
    cli("demo")
    first = cli.demo_commits()
    cli("demo")
    assert cli.demo_commits() == first

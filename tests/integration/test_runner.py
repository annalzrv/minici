import os
import sys
import time
from pathlib import Path

import pytest

from minici.adapters.runner import SubprocessRunner, minimal_env
from minici.domain.models import StepStatus

pytestmark = pytest.mark.integration

PY = sys.executable


@pytest.fixture
def runner() -> SubprocessRunner:
    return SubprocessRunner()


def test_exit_zero_passes(runner: SubprocessRunner, tmp_path: Path) -> None:
    result = runner.run([PY, "-c", "print('hello')"], tmp_path, 10)
    assert result.status is StepStatus.PASSED
    assert result.exit_code == 0
    assert "hello" in result.output


def test_non_zero_exit_fails_and_keeps_code(runner: SubprocessRunner, tmp_path: Path) -> None:
    result = runner.run([PY, "-c", "import sys; sys.exit(3)"], tmp_path, 10)
    assert result.status is StepStatus.FAILED
    assert result.exit_code == 3


def test_stderr_is_captured(runner: SubprocessRunner, tmp_path: Path) -> None:
    result = runner.run([PY, "-c", "import sys; sys.stderr.write('boom')"], tmp_path, 10)
    assert "boom" in result.output


def test_hanging_command_times_out(runner: SubprocessRunner, tmp_path: Path) -> None:
    result = runner.run([PY, "-c", "import time; time.sleep(30)"], tmp_path, 0.5)
    assert result.status is StepStatus.TIMEOUT
    assert result.exit_code is None
    assert result.duration_s < 5


def test_missing_command_is_an_error(runner: SubprocessRunner, tmp_path: Path) -> None:
    result = runner.run(["mypyy-does-not-exist"], tmp_path, 10)
    assert result.status is StepStatus.ERROR
    assert "cannot start 'mypyy-does-not-exist'" in result.output


def test_arguments_arrive_unchanged(runner: SubprocessRunner, tmp_path: Path) -> None:
    tricky = "two words; echo $HOME | cat 'quoted' *"
    result = runner.run([PY, "-c", "import sys; print(sys.argv[1])", tricky], tmp_path, 10)
    assert result.output.strip() == tricky


def test_runs_in_given_directory(runner: SubprocessRunner, tmp_path: Path) -> None:
    (tmp_path / "marker.txt").write_text("here")
    result = runner.run([PY, "-c", "print(open('marker.txt').read())"], tmp_path, 10)
    assert result.output.strip() == "here"


def test_output_is_cut_to_the_tail(tmp_path: Path) -> None:
    runner = SubprocessRunner(max_output_chars=100)
    result = runner.run([PY, "-c", "print('a' * 5000 + 'END')"], tmp_path, 10)
    assert len(result.output) == 100
    assert result.output.rstrip().endswith("END")


def test_secrets_do_not_leak_into_steps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "secret")
    runner = SubprocessRunner()
    code = "import os; print(os.environ.get('TELEGRAM_BOT_TOKEN', 'absent'))"
    result = runner.run([PY, "-c", code], tmp_path, 10)
    assert result.output.strip() == "absent"


def test_minimal_env_keeps_only_safe_keys() -> None:
    env = minimal_env({"PATH": "/bin", "AWS_SECRET": "x", "HOME": "/h"})
    assert env == {"PATH": "/bin", "HOME": "/h"}


def is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_timeout_also_stops_child_processes(runner: SubprocessRunner, tmp_path: Path) -> None:
    code = (
        "import subprocess, time; "
        "child = subprocess.Popen(['sleep', '30']); "
        "open('child.pid', 'w').write(str(child.pid)); "
        "time.sleep(30)"
    )
    result = runner.run([PY, "-c", code], tmp_path, 1)
    assert result.status is StepStatus.TIMEOUT
    child_pid = int((tmp_path / "child.pid").read_text())
    deadline = time.monotonic() + 3
    while is_alive(child_pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not is_alive(child_pid)

from __future__ import annotations

import contextlib
import logging
import os
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from minici.domain.models import StepStatus
from minici.ports import CommandResult

log = logging.getLogger(__name__)

PASSED_ENV_VARS = ("PATH", "HOME", "LANG", "TMPDIR")


def minimal_env(source: Mapping[str, str]) -> dict[str, str]:
    return {key: source[key] for key in PASSED_ENV_VARS if key in source}


class SubprocessRunner:
    def __init__(self, max_output_chars: int = 64_000, env: Mapping[str, str] | None = None):
        self.max_output_chars = max_output_chars
        self.env = dict(env) if env is not None else minimal_env(os.environ)

    def run(self, argv: Sequence[str], cwd: Path, timeout_s: float) -> CommandResult:
        started = time.monotonic()
        try:
            process = subprocess.Popen(
                list(argv),
                cwd=cwd,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                start_new_session=True,
            )
        except OSError as exc:
            log.warning("cannot start %s: %s", argv[0], exc.strerror)
            return CommandResult(
                StepStatus.ERROR,
                None,
                self._since(started),
                f"cannot start {argv[0]!r}: {exc.strerror}",
            )
        try:
            output, _ = process.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            log.warning("%s timed out after %.1fs", argv[0], timeout_s)
            self._kill_group(process)
            output, _ = process.communicate()
            return CommandResult(StepStatus.TIMEOUT, None, self._since(started), self._tail(output))
        status = StepStatus.PASSED if process.returncode == 0 else StepStatus.FAILED
        return CommandResult(status, process.returncode, self._since(started), self._tail(output))

    @staticmethod
    def _kill_group(process: subprocess.Popen[str]) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)

    def _tail(self, output: str) -> str:
        return output[-self.max_output_chars :]

    @staticmethod
    def _since(started: float) -> float:
        return time.monotonic() - started

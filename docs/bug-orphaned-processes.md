# Bug: a timed-out step left its child processes running

## Symptom

The first runner used `subprocess.run(..., timeout=...)`. A step that started its own child process and then hung was reported as `timeout` correctly, but the child kept running after the step was over. In a real CI this leaks processes on every hanging run: a test suite that starts a server or a worker would leave it behind, using CPU and ports.

## How it was found

I expected the problem to show up as the runner hanging, so the first regression test only measured the duration. It passed: on POSIX, `subprocess.run` kills the direct child and returns without waiting for the grandchild. The test was then changed to record the grandchild's pid and check whether it is still alive after the timeout. It failed: the `sleep 30` started by the step was still running.

## Cause

`subprocess.run` kills only the process it started. Processes started by that process are not its concern, so they get re-parented and continue.

## Fix

The step now starts with `Popen(..., start_new_session=True)`, which puts it and everything it starts into a new process group. On timeout the runner kills the whole group with `os.killpg(pid, SIGKILL)` and then collects the output.

## Regression test

`tests/integration/test_runner.py::test_timeout_also_stops_child_processes`

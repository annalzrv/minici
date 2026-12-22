# Design and course topics

The reasoning behind the code. The README has the commands and results.

## Architecture

```
CLI ─────┐
Bot ─────┼──> services (ProjectService, RunService, ScheduleService) ──> domain (models, rules)
Scheduler┘                        │
                                  └──> ports (Protocols) <── adapters (SQLite, git, subprocess,
                                                                       clock, Telegram)
```

The interfaces only parse input and format output. The services carry out whole operations. The domain holds the data and the rules and does no I/O, so a rule like "a run with a timed-out step is failed" is tested without git, processes, a database or Telegram. Anything that touches the outside world sits behind a Protocol in `ports.py`, and `app.py` is the one place where real adapters are plugged in.

## What happens in a run

1. `RunService.trigger` loads the project and its steps and selects them (all, or the one given with `--step`). Errors here, such as an unknown project or step, go straight back to the caller, because no run exists yet.
2. The commit is either the one given (validated as 40 hex characters) or the branch head from `git ls-remote`, which does not need a clone.
3. A run row is created as `queued`, then moved to `running`.
4. Inside `tempfile.TemporaryDirectory`, git clones the repository and checks out exactly that commit in detached mode.
5. The steps run in order through the `CommandRunner`. Each result is saved as soon as it exists. After the first step that does not pass, the remaining steps are recorded as `skipped`.
6. The run is finished. Its status is derived from the step results: any `error` gives `error`, any `failed` or `timeout` gives `failed`, all `passed` gives `passed`, and no results at all gives `error`, so a run that checked nothing never looks green.
7. `RunService.progress()` is a generator that yields the run after each of these changes: created, started, each finished step, and done. The CLI prints every step the moment it finishes, and `trigger()` simply keeps the last value. A generator fits because the caller decides what to do with each state while the run is still going, without callbacks, and the service code stays a plain top-to-bottom loop. Errors that happen before a run exists are raised on the first `next()`. The iterator has to be consumed to the end, otherwise the run stays `running`; both callers do.
8. A `GitError` or any unexpected exception turns the run into `error` with a message; the exception never leaves `execute`. The temporary folder is removed in every case. The notifier is called last, and its failure is only logged.

## Data model

| Table | One row | Notes |
|---|---|---|
| `projects` | a registered repository | `name` is unique |
| `steps` | one configured command | ordered by `position`; `argv` stored as a JSON list |
| `runs` | one check of one commit | `commit_sha`, `trigger`, `only_step`, `status`, times, `error_message`; index on `(project_id, id)` |
| `step_results` | the outcome of one step in one run | status, exit code, duration, output tail |
| `schedules` | the automatic check of a project | one per project; `next_due_at`, `enabled` |

Foreign keys use `ON DELETE CASCADE`, so removing a project removes its steps, runs, results and schedule in one statement. Each storage call opens its own connection inside `with`, which commits on success and rolls back on an exception, and closes it in `finally`. WAL mode lets the bot write while the CLI reads.

The history of all projects lives in the same tables, separated by `project_id`. The log file `data/minici.log` is not history: it is the service's own diagnostics (what was started, what failed and why) and nothing reads it back.

## Scheduler

`ScheduleService.tick()` is a step function: it reads the clock once, finds due schedules, moves each one's `next_due_at` forward before running it, and triggers a check only if the branch head differs from the last full run's commit. Moving the due time first means a crash during a check cannot make the same schedule fire in a loop, and after downtime the next due time is computed from now, so missed ticks do not pile up. The CLI loop and the bot's job queue both just call `tick()`; tests call it with a fake clock and never wait.

## Object model

- Models are dataclasses. `Project`, `Step`, `StepResult`, `Run` and `Schedule` are frozen: once created they never change, so a `Run` the bot is formatting cannot be modified by the service at the same time. A state change creates a new object with `dataclasses.replace` inside one of the transition functions in `rules.py` (`start_run`, `record_result`, `finish_run`, `fail_run`), and each of them refuses illegal moves, such as finishing a run that is not running.
- Invariants are checked in `__post_init__`: names are slugs, commits are 40 hex characters, steps have a command and a positive timeout, schedules a positive interval. An invalid model cannot exist.
- Equality is value equality from the dataclass, which is what the storage tests rely on: a run read back from SQLite equals the run that was saved.
- No accidentally shared state: `Step.argv` and `Run.results` are tuples, so a frozen object cannot hold a list someone else could change. The test fakes use `field(default_factory=...)` for the same reason.
- An example with references, from `test_recording_results_does_not_touch_the_original_run`: `running` and `updated` are two different objects; `record_result` builds a new tuple of results, so whoever still holds `running` sees it unchanged.
- Lifecycle of a run: created by storage as `queued`, replaced by new objects as it moves to `running` and to a finished status, saved after each step, then only read. A finished run is never modified again.
- Exceptions form a small hierarchy under `MiniCIError` (`ValidationError`, `NotFoundError`, `GitError`, `InvalidTransitionError`, `NotificationError`). The CLI and the bot catch that base class and show its message; anything else is a bug, so it is logged with its traceback and the user sees a generic message.

## Course topics

| Topic | Where |
|---|---|
| Object model and OOP | frozen models with invariants and value equality, transition functions, `RunStatus.is_finished` property (`domain/`) |
| Composition and polymorphism | services receive their dependencies; `Storage` has two implementations (`SqliteStorage`, `MemoryStorage`) that pass the same contract tests in `tests/test_storage_contract.py`; `CommandRunner`, `GitClient`, `Clock`, `Notifier` have real and fake versions. Inheritance only where it helps: the exception hierarchy and `StrEnum` |
| Collections and protocols | sets for status aggregation (`run_status`), dicts by id in `MemoryStorage` (O(1) lookups), tuples for immutable sequences, the SQLite index making history O(log n + k), `RunService.progress()` is a generator that streams the states of a run to the CLI (see above). Context managers: `_connect`, `TemporaryDirectory`, `contextlib.suppress`. Decorators: `@guarded` in the bot, `@contextmanager`, `@property`, `@staticmethod` |
| Modules and packages | `src/` layout, `minici` entry point and `python -m minici`; importing any module starts nothing |
| Environments and dependencies | `pyproject.toml`, `uv.lock`, Python ≥ 3.12, dev tools in a separate dependency group |
| Typing and analysis | annotations everywhere in `src/`, `mypy --strict`, `ruff` for lint and format, configuration in `pyproject.toml` |
| Errors and resources | validation in models and services, readable messages, connections closed in `finally`, temporary folders always removed, timeouts on every git call (120 s), every step (per step) and every Telegram request (10 s) |
| Testing and debugging | 80 unit and 42 integration tests, fixtures (`sample_repo`, fakes), a fake clock and fake Telegram, end-to-end tests for the CLI and for bot handlers; the documented bug in `docs/bug-orphaned-processes.md` with its regression test |
| Logging | configured once in `logging_setup.py`: everything to `data/minici.log`, only warnings to stderr so logs never mix with CLI output; `httpx` is kept at WARNING because Telegram URLs contain the token, and notifier errors never include it |
| Profiling | `bench/profile_run.py`, results in the README and `bench/results/` |
| Git | small commits, CI on every push, a working branch merged through a reviewed pull request, tag `v1.0.0` |

## Decisions I did not take

- No ORM: five tables do not need one, and plain SQL keeps every query visible.
- No `shell=True`: commands are argument lists, so nothing in a step definition is interpreted by a shell.
- No inheritance between storages: they share a Protocol, not a base class, because they share no code.
- No async in the services: they are plain synchronous code; the bot calls them with `asyncio.to_thread`, so one design serves the CLI and the bot.

# Mini CI

A small continuous integration system. You register a trusted git repository with a fixed list of checks (lint, type check, tests). Mini CI then checks out an exact commit into a fresh folder, runs the checks one by one with time limits, and keeps every result. It can be used from the command line or from a Telegram bot; both use the same services and the same SQLite database, so a run started in one shows up in the other.

I built it as the final project of the MSAI Python course (topic 7, Mini CI System).

| What it does | How it is shown |
|---|---|
| Checks an exact commit, never "whatever is on disk" | each run stores the full 40-character hash and checks it out in a fresh temporary folder |
| Keeps the history of every project | a failed and a fixed commit of the demo project both stay listed |
| Survives failing, hanging and broken runs | a timeout kills the step and every process it started; a crash or clone error becomes an `error` run, and the next run works |
| Runs checks on a schedule | the scheduler checks each due project, but only when the branch has a commit that was not checked yet |
| Works from two interfaces | CLI and Telegram bot over the same services; the bot also sends results of scheduled checks |
| Is tested | 114 tests: 89 unit tests that need no git or network, 25 integration tests with real git, real processes and SQLite files |

## Quick start

Requires Python 3.12+, git, and [uv](https://docs.astral.sh/uv/). macOS or Linux (the runner uses process groups).

```sh
uv sync
cp .env.example .env
uv run minici demo
```

`minici demo` creates a small calculator repository with two commits, one where `divide` is broken and one that fixes it, and registers it as the project `demo`. It prints both commit hashes. Then:

```sh
uv run minici check run demo --commit <first hash>   # FAILED, exit code 1
uv run minici check run demo                         # PASSED, the branch head
uv run minici run list demo                          # both runs
uv run minici run logs 1 --step test                 # the failing assertion
```

The first check prints:

```
demo #1 FAILED at 952c844d06
  compile  passed     0.0s  exit 0
  test     failed     0.0s  exit 1
  total 0.2s
```

## Command line

| Command | What it does |
|---|---|
| `minici init` | create the database |
| `minici demo` | create the demo repository and project |
| `minici project add NAME URL [--branch B] [--step NAME=COMMAND ...] [--timeout S]` | register a repository; without `--step`, the steps are `uv run ruff check .`, `uv run mypy` and `uv run pytest -q` |
| `minici project list`, `project show NAME`, `project remove NAME` | inspect or remove projects (removing deletes the history too) |
| `minici check run NAME [--commit SHA] [--step NAME]` | check a commit now; exit code 0 only if the run passed |
| `minici run list NAME [--limit N]`, `run show ID`, `run logs ID [--step NAME]` | history, one run, and the output of its steps |
| `minici schedule set NAME --every MIN`, `schedule off NAME`, `schedule list` | automatic checks |
| `minici scheduler [--once] [--interval S]` | run due scheduled checks in a loop |
| `minici bot` | start the Telegram bot, which also runs the scheduler |

Every command has `--help`. Errors go to stderr with exit code 1; wrong arguments exit with 2.

```sh
uv run minici project add mine /Users/me/code/mine --step "lint=ruff check ." --step "test=python -m pytest -q"
```

## Telegram bot

Create a bot with @BotFather, put the token in `.env`, add your chat id (ask @userinfobot) to `MINICI_ALLOWED_CHAT_IDS`, and start it with `uv run minici bot`. It uses polling, so it works on a laptop without a public address.

| Command | Reply |
|---|---|
| `/run demo` | "Checking demo...", then the result with **Logs** and **Re-run** buttons |
| `/run demo test` | only the `test` step |
| `/runs demo` | the last 10 runs |
| `/logs 12`, `/logs 12 test` | the output of the failing step, or of the named one |
| `/schedule demo 30`, `/schedule demo off` | automatic checks; their results arrive as messages |
| `/projects`, `/help` | |

Messages from chats that are not in the list get "This bot is private." and nothing runs. Run results are sent as a monospace block so the columns line up.

## Configuration

| Variable | Meaning | Default |
|---|---|---|
| `MINICI_DB` | SQLite file shared by the CLI and the bot | `data/minici.sqlite3` |
| `MINICI_ALLOWED_REPOS` | comma-separated prefixes of repositories that may be registered | empty (only the demo) |
| `TELEGRAM_BOT_TOKEN` | bot token, only needed for `minici bot` | empty |
| `MINICI_ALLOWED_CHAT_IDS` | comma-separated chat ids allowed to use the bot | empty |
| `MINICI_LOG_LEVEL` | level of the log file `data/minici.log` | `INFO` |

`.env` is ignored by git. All times are stored and shown in UTC.

## Checks

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest                     # all 114 tests, about 4 s
uv run pytest -m "not integration"  # 89 tests without git or processes, under 1 s
```

GitHub Actions runs the same commands on every push and pull request (`.github/workflows/checks.yml`).

## Why these choices

- **Fixed commands stored in our database, run as argument lists.** A check executes code, so the commands come from whoever registered the project, never from the repository, and are never passed through a shell. Arguments with spaces, quotes or `$` arrive unchanged, and a test proves it.
- **An allowlist of repository prefixes.** Only repositories you trust can be registered; paths are normalised first, so `/allowed/../secrets` and `/allowed-evil/` are refused.
- **A fresh temporary folder per run, deleted afterwards.** Nothing leaks from one run to the next, and the result belongs to the commit, not to leftovers on disk.
- **`failed` and `error` are different.** `failed` means the checked code said no (a step exited non-zero or timed out). `error` means Mini CI could not do its job (clone failed, unknown commit, a command could not start). The first is fixed in the repository, the second in the CI setup.
- **Steps run with a minimal environment** (`PATH`, `HOME`, `LANG`, `TMPDIR`), so the bot token never reaches the checked code.
- **SQLite with plain SQL, no ORM.** Five tables, every query visible, no server, and WAL mode so the bot and the CLI can use the file at the same time.
- **Polling, not webhooks.** The scheduler asks git for the branch head; a webhook would need a public address. Commits that were already checked are skipped.

The reasoning for each part, the data model and the course-topic map are in [docs/DETAILS.md](docs/DETAILS.md).

## Profiling

`uv run python bench/profile_run.py` runs 20 full checks of the demo project under cProfile and times the history query on a database with 5,020 runs.

| Measurement | Result |
|---|---|
| Full check of the demo repo (clone, checkout, 2 steps, saving) | **183 ms per run** |
| Waiting for git (resolve branch, clone, verify, checkout) | 92 ms, 50% |
| Waiting for the two steps | 77 ms, 42% |
| Saving to SQLite (after each step and at the end) | 5 ms, 3% |
| History of the last 20 runs out of 5,020 | **0.94 ms** |

Almost all the time is spent waiting for other processes; Mini CI's own code is a few percent, so I did not optimise it. On a real project the steps take seconds and dominate even more. If clone time ever mattered, the next step would be keeping one clone per project and fetching into it. The history stays fast because of the `(project_id, id)` index. The full profile is in `bench/results/check_run.txt`.

## Bug I found and fixed

A timed-out step left its child processes running. The first runner used `subprocess.run(timeout=...)`, which kills only the process it started, so a test suite that had started a server or a `sleep` left it behind. The step now runs in its own process group, and on timeout the whole group is killed. Details and the regression test: [docs/bug-orphaned-processes.md](docs/bug-orphaned-processes.md).

## Limitations

- Only trusted repositories. Steps run as your user without a container, so a malicious repository could do anything you can. Containers and a separate worker are the extensions for that.
- One run at a time per command; the bot can run several at once in threads, but there is no queue and no limit.
- Every run clones the repository again.
- Output is cut to the last 64,000 characters per step.
- The default steps need `uv` in `PATH` and a project managed by uv.
- POSIX only (`start_new_session`, `killpg`).

## Project layout

```
src/minici/
  domain/       models.py, rules.py, errors.py   # no I/O
  services/     projects.py, runs.py, schedules.py
  ports.py      Protocols: Storage, GitClient, CommandRunner, Clock, Notifier
  adapters/     sqlite_store.py + schema.sql, memory_store.py, git.py, runner.py,
                clock.py, telegram_notifier.py
  cli.py, bot.py, app.py, formatting.py, demo.py, config.py, logging_setup.py
tests/          unit/, integration/, test_storage_contract.py, fakes.py, conftest.py
bench/          profile_run.py, results/
docs/           DETAILS.md, bug-orphaned-processes.md
```

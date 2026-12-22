# Mini CI

Mini CI runs a fixed list of checks (lint, type check, tests) on an exact commit of a trusted git repository and keeps every result. It can be used from the command line or from a Telegram bot, which share the same services and the same SQLite database.

I built it as the final project of the MSAI Python course (topic 7, Mini CI System).

## Quick start
Requires Python 3.12+, git and [uv](https://docs.astral.sh/uv/), on macOS or Linux.

```sh
uv sync
cp .env.example .env
uv run minici demo                    # sample repo: a broken commit, then a fix
uv run minici check run demo --commit 7d8c3c44d2837ed1f8a37510de5108409c21076e
uv run minici check run demo          # the branch head
uv run minici run list demo
uv run minici run logs 1 --step test
```

The demo commits have fixed dates, so their hashes are the same on every machine. Steps are printed as soon as they finish:

```
Checking demo #1 at 7d8c3c44d2
  compile  passed     0.0s  exit 0
  test     failed     0.0s  exit 1
FAILED in 0.2s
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
| `/add mine ~/code/mine [branch]`, `/remove mine` | register or remove a project (default steps: ruff, mypy, pytest via uv) |
| `/projects`, `/help` | |

Messages from chats that are not in the list get "This bot is private." and nothing runs. Run results are sent as a monospace block so the columns line up.

## Configuration
Set in `.env` (see `.env.example`): `MINICI_DB` (default `data/minici.sqlite3`), `MINICI_ALLOWED_REPOS` (comma-separated prefixes of repositories that may be registered, such as `~/code/` or `https://github.com/you/`; `~` is your home folder), `TELEGRAM_BOT_TOKEN`, `MINICI_ALLOWED_CHAT_IDS` and `MINICI_LOG_LEVEL`. Logs go to `data/minici.log`. Times are in UTC.

## Checks
```sh
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
```
122 tests: 80 run without git, processes or files in under a second, 42 use real git, processes and SQLite files. GitHub Actions runs the same checks on every push.

## How it works
Each run stores the full commit hash, clones the repository into a fresh temporary folder and checks out that commit. Steps run in order with a time limit; after the first one that does not pass, the rest are skipped. A run is `failed` when the checked code said no and `error` when Mini CI itself could not do its job, such as a failed clone. Runs and step outputs are rows in SQLite, so the history of every project survives restarts. The reasoning behind each choice is in [docs/DETAILS.md](docs/DETAILS.md).

## Profiling
A full check of the demo repository takes 183 ms, and almost all of it is waiting for git (50%) and the steps (42%), so I did not optimise Mini CI's own code. Listing the last 20 runs out of 5,020 takes 0.94 ms (`bench/profile_run.py`, results in `bench/results/`).

## Bug I fixed
A timed-out step left its child processes running, because `subprocess.run` kills only the process it started. Steps now run in their own process group, and the whole group is killed on timeout ([docs/bug-orphaned-processes.md](docs/bug-orphaned-processes.md)).

## Limitations
- Steps run as your user without a container, so only trusted repositories can be registered.
- Every run clones the repository again.
- Step output is cut to the last 64,000 characters.
- POSIX only (process groups).

## More
- [docs/DETAILS.md](docs/DETAILS.md): architecture, the life of a run, the data model, the object model, the map of course topics, and the features I chose not to use.
- [docs/bug-orphaned-processes.md](docs/bug-orphaned-processes.md): how the bug was found and its regression test.
- `bench/results/`: the profile behind the numbers above.

Built with python-telegram-bot, httpx and python-dotenv; checked with ruff, mypy and pytest.

## Repo layout
```
src/minici/domain/        models, rules and errors, with no I/O
src/minici/services/      projects, runs, schedules
src/minici/ports.py       Protocols for storage, git, the runner, the clock and the notifier
src/minici/adapters/      SQLite and in-memory storage, git, subprocess runner, clock, Telegram notifier
src/minici/cli.py         command line
src/minici/bot.py         Telegram bot
src/minici/app.py         wires real adapters into the services
src/minici/demo.py        the demo repository
tests/                    unit and integration tests, fakes, storage contract tests
bench/                    profiling script and results
docs/                     DETAILS.md, the bug write-up
```

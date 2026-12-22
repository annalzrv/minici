# Mini CI

A tiny CI system. It runs a fixed list of checks (lint, type check, tests) on a commit of a trusted repository, records each step's result, and keeps the history. It has two interfaces that share one service and one SQLite database: a CLI and a Telegram bot.

Work in progress; this README grows with the project.

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
cp .env.example .env   # then fill in the values
```

## Checks

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

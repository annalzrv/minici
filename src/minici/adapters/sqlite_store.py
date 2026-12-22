from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from importlib.resources import files
from pathlib import Path

from minici.domain.errors import NotFoundError, ValidationError
from minici.domain.models import (
    Project,
    Run,
    RunStatus,
    Schedule,
    Step,
    StepResult,
    StepStatus,
    Trigger,
)

SCHEMA = files("minici.adapters").joinpath("schema.sql").read_text()


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _required_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class SqliteStorage:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def add_project(self, name: str, repo_url: str, branch: str, steps: Sequence[Step]) -> Project:
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT INTO projects (name, repo_url, branch) VALUES (?, ?, ?)",
                    (name, repo_url, branch),
                )
            except sqlite3.IntegrityError:
                raise ValidationError(f"project {name!r} already exists") from None
            project_id = cursor.lastrowid
            assert project_id is not None
            project = Project(project_id, name, repo_url, branch)
            conn.executemany(
                "INSERT INTO steps (project_id, position, name, argv, timeout_s)"
                " VALUES (?, ?, ?, ?, ?)",
                [
                    (project_id, position, step.name, json.dumps(step.argv), step.timeout_s)
                    for position, step in enumerate(steps)
                ],
            )
        return project

    def get_project(self, name: str) -> Project:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise NotFoundError(f"no project named {name!r}")
        return self._project(row)

    def get_project_by_id(self, project_id: int) -> Project:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"no project with id {project_id}")
        return self._project(row)

    def list_projects(self) -> list[Project]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY name").fetchall()
        return [self._project(row) for row in rows]

    def remove_project(self, name: str) -> None:
        with self._connect() as conn:
            deleted = conn.execute("DELETE FROM projects WHERE name = ?", (name,)).rowcount
        if not deleted:
            raise NotFoundError(f"no project named {name!r}")

    def get_steps(self, project_id: int) -> list[Step]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM steps WHERE project_id = ? ORDER BY position", (project_id,)
            ).fetchall()
        return [Step(row["name"], tuple(json.loads(row["argv"])), row["timeout_s"]) for row in rows]

    def create_run(
        self,
        project_id: int,
        commit_sha: str,
        trigger: Trigger,
        created_at: datetime,
        only_step: str | None = None,
    ) -> Run:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO runs (project_id, commit_sha, trigger, only_step, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (project_id, commit_sha, trigger, only_step, RunStatus.QUEUED, _iso(created_at)),
            )
            run_id = cursor.lastrowid
        assert run_id is not None
        return Run(run_id, project_id, commit_sha, trigger, RunStatus.QUEUED, created_at, only_step)

    def save_run(self, run: Run) -> None:
        with self._connect() as conn:
            updated = conn.execute(
                "UPDATE runs SET status = ?, started_at = ?, finished_at = ?, error_message = ?"
                " WHERE id = ?",
                (
                    run.status,
                    _iso(run.started_at),
                    _iso(run.finished_at),
                    run.error_message,
                    run.id,
                ),
            ).rowcount
            if not updated:
                raise NotFoundError(f"no run with id {run.id}")
            conn.execute("DELETE FROM step_results WHERE run_id = ?", (run.id,))
            conn.executemany(
                "INSERT INTO step_results"
                " (run_id, position, step_name, status, exit_code, duration_s, output)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (run.id, position, r.step_name, r.status, r.exit_code, r.duration_s, r.output)
                    for position, r in enumerate(run.results)
                ],
            )

    def get_run(self, run_id: int) -> Run:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"no run with id {run_id}")
            return self._run(conn, row)

    def list_runs(self, project_id: int, limit: int = 20) -> list[Run]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
            return [self._run(conn, row) for row in rows]

    def set_schedule(self, schedule: Schedule) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO schedules (project_id, every_minutes, next_due_at, enabled)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT (project_id) DO UPDATE SET"
                " every_minutes = excluded.every_minutes,"
                " next_due_at = excluded.next_due_at,"
                " enabled = excluded.enabled",
                (
                    schedule.project_id,
                    schedule.every_minutes,
                    _iso(schedule.next_due_at),
                    int(schedule.enabled),
                ),
            )

    def get_schedule(self, project_id: int) -> Schedule | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM schedules WHERE project_id = ?", (project_id,)
            ).fetchone()
        return self._schedule(row) if row else None

    def list_schedules(self) -> list[Schedule]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM schedules ORDER BY project_id").fetchall()
        return [self._schedule(row) for row in rows]

    @staticmethod
    def _project(row: sqlite3.Row) -> Project:
        return Project(row["id"], row["name"], row["repo_url"], row["branch"])

    @staticmethod
    def _schedule(row: sqlite3.Row) -> Schedule:
        return Schedule(
            row["project_id"],
            row["every_minutes"],
            _required_time(row["next_due_at"]),
            bool(row["enabled"]),
        )

    @staticmethod
    def _run(conn: sqlite3.Connection, row: sqlite3.Row) -> Run:
        result_rows = conn.execute(
            "SELECT * FROM step_results WHERE run_id = ? ORDER BY position", (row["id"],)
        ).fetchall()
        results = tuple(
            StepResult(
                r["step_name"],
                StepStatus(r["status"]),
                r["exit_code"],
                r["duration_s"],
                r["output"],
            )
            for r in result_rows
        )
        return Run(
            id=row["id"],
            project_id=row["project_id"],
            commit_sha=row["commit_sha"],
            trigger=Trigger(row["trigger"]),
            status=RunStatus(row["status"]),
            created_at=_required_time(row["created_at"]),
            only_step=row["only_step"],
            started_at=_time(row["started_at"]),
            finished_at=_time(row["finished_at"]),
            error_message=row["error_message"],
            results=results,
        )

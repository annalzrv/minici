from __future__ import annotations

import argparse
import cProfile
import pstats
import tempfile
import time
from pathlib import Path

from minici.app import build_app
from minici.config import load_settings
from minici.demo import DEMO_STEPS, create_demo_repo


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile full checks of the demo project.")
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--history", type=int, default=5000)
    parser.add_argument("--out", type=Path, default=Path("bench/results"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        settings = load_settings({"MINICI_DB": f"{tmp}/ci.sqlite3"})
        app = build_app(settings)
        repo = app.demo_dir / "calculator"
        create_demo_repo(repo)
        app.projects.add("demo", str(repo), "main", DEMO_STEPS)

        profiler = cProfile.Profile()
        started = time.perf_counter()
        profiler.enable()
        for _ in range(args.runs):
            app.runs.trigger("demo")
        profiler.disable()
        per_run = (time.perf_counter() - started) / args.runs

        with (args.out / "check_run.txt").open("w") as report:
            pstats.Stats(profiler, stream=report).sort_stats("cumulative").print_stats(25)

        storage = app.runs.storage
        project = app.projects.get("demo")
        run = app.runs.get(1)
        for _ in range(args.history):
            storage.create_run(project.id, run.commit_sha, run.trigger, run.created_at)
        started = time.perf_counter()
        for _ in range(100):
            app.runs.history("demo", limit=20)
        history_ms = (time.perf_counter() - started) / 100 * 1000

    print(f"full check of the demo repo: {per_run * 1000:.0f} ms per run ({args.runs} runs)")
    print(f"history of the last 20 runs out of {args.history + args.runs}: {history_ms:.2f} ms")
    print(f"profile: {args.out / 'check_run.txt'}")


if __name__ == "__main__":
    main()

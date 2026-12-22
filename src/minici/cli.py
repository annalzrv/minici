from __future__ import annotations

import argparse
import shlex
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from minici import __version__
from minici.app import App, build_app
from minici.config import load_settings
from minici.demo import DEMO_STEPS, create_demo_repo
from minici.domain.errors import MiniCIError, ValidationError
from minici.domain.models import RunStatus, Step
from minici.formatting import duration, run_line, run_summary, step_line
from minici.logging_setup import setup_logging
from minici.services.projects import DEFAULT_STEPS

Handler = Callable[[App, argparse.Namespace], int]


def parse_step(text: str, timeout_s: float) -> Step:
    name, sep, command = text.partition("=")
    if not sep or not command.strip():
        raise ValidationError(f"invalid step {text!r}: expected NAME=COMMAND")
    return Step(name.strip(), tuple(shlex.split(command)), timeout_s)


def cmd_init(app: App, args: argparse.Namespace) -> int:
    print(f"Database ready at {app.settings.db_path}")
    return 0


def cmd_demo(app: App, args: argparse.Namespace) -> int:
    path = app.demo_dir / "calculator"
    buggy, fixed = create_demo_repo(path)
    if any(p.name == "demo" for p in app.projects.all()):
        app.projects.remove("demo")
    app.projects.add("demo", str(path), "main", DEMO_STEPS)
    shown = path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path
    print(f"Created project 'demo' from {shown}")
    print(f"  {buggy[:10]} Add calculator (divide is broken)")
    print(f"  {fixed[:10]} Fix divide (branch head)")
    print("Try:")
    print(f"  minici check run demo --commit {buggy}")
    print("  minici check run demo")
    return 0


def cmd_project_add(app: App, args: argparse.Namespace) -> int:
    steps = [parse_step(s, args.timeout) for s in args.step] if args.step else DEFAULT_STEPS
    project = app.projects.add(args.name, args.repo_url, args.branch, steps)
    print(f"Added project {project.name!r} ({project.repo_url}, branch {project.branch})")
    return 0


def cmd_project_list(app: App, args: argparse.Namespace) -> int:
    projects = app.projects.all()
    if not projects:
        print("No projects yet. Add one with `minici project add` or `minici demo`.")
    for project in projects:
        print(f"{project.name:<20} {project.branch:<12} {project.repo_url}")
    return 0


def cmd_project_show(app: App, args: argparse.Namespace) -> int:
    project = app.projects.get(args.name)
    print(f"{project.name}: {project.repo_url} (branch {project.branch})")
    for step in app.projects.steps(args.name):
        print(f"  {step.name:<10} {step.timeout_s:>5.0f}s  {shlex.join(step.argv)}")
    return 0


def cmd_project_remove(app: App, args: argparse.Namespace) -> int:
    app.projects.remove(args.name)
    print(f"Removed project {args.name!r} and its history")
    return 0


def cmd_check_run(app: App, args: argparse.Namespace) -> int:
    width = max(len(step.name) for step in app.projects.steps(args.name))
    printed = 0
    for run in app.runs.progress(args.name, commit_sha=args.commit, only_step=args.step):
        if run.status is RunStatus.QUEUED:
            print(f"Checking {args.name} #{run.id} at {run.commit_sha[:10]}", flush=True)
        for result in run.results[printed:]:
            print(step_line(result, width), flush=True)
        printed = len(run.results)
    if run.error_message:
        print(f"  {run.error_message}")
    print(f"{run.status.upper()} in {duration(run)}")
    return 0 if run.status is RunStatus.PASSED else 1


def cmd_run_list(app: App, args: argparse.Namespace) -> int:
    runs = app.runs.history(args.name, args.limit)
    if not runs:
        print(f"No runs for {args.name!r} yet.")
    for run in runs:
        print(run_line(run))
    return 0


def cmd_run_show(app: App, args: argparse.Namespace) -> int:
    run = app.runs.get(args.run_id)
    project = app.projects.get_by_id(run.project_id)
    print(run_summary(project.name, run))
    return 0


def cmd_run_logs(app: App, args: argparse.Namespace) -> int:
    run = app.runs.get(args.run_id)
    results = [r for r in run.results if args.step in (None, r.step_name)]
    if args.step and not results:
        raise ValidationError(f"run {run.id} has no step named {args.step!r}")
    if run.error_message:
        print(f"error: {run.error_message}")
    for result in results:
        print(f"===== {result.step_name} ({result.status}) =====")
        print(result.output.rstrip() or "(no output)")
    return 0


def cmd_schedule_set(app: App, args: argparse.Namespace) -> int:
    app.schedules.set(args.name, args.every)
    print(f"{args.name!r} will be checked every {args.every} min while the scheduler runs")
    return 0


def cmd_schedule_off(app: App, args: argparse.Namespace) -> int:
    app.schedules.disable(args.name)
    print(f"Scheduled checks of {args.name!r} are off")
    return 0


def cmd_schedule_list(app: App, args: argparse.Namespace) -> int:
    schedules = app.schedules.all()
    if not schedules:
        print("No schedules.")
    for project, schedule in schedules:
        state = "on " if schedule.enabled else "off"
        due = schedule.next_due_at.strftime("%Y-%m-%d %H:%M")
        print(f"{project.name:<20} {state} every {schedule.every_minutes} min, next {due} UTC")
    return 0


def cmd_scheduler(app: App, args: argparse.Namespace) -> int:
    while True:
        runs = app.schedules.tick()
        for run in runs:
            project = app.projects.get_by_id(run.project_id)
            print(run_line(run).replace(f"#{run.id}", f"{project.name} #{run.id}", 1), flush=True)
        if args.once:
            if not runs:
                print("Nothing to run: no schedule is due, or the branch head is already checked.")
            return 0
        time.sleep(args.interval)


def cmd_bot(app: App, args: argparse.Namespace) -> int:
    settings = app.settings
    if not settings.telegram_token:
        raise ValidationError("TELEGRAM_BOT_TOKEN is not set; put it in .env")
    if not settings.allowed_chat_ids:
        raise ValidationError("MINICI_ALLOWED_CHAT_IDS is empty; nobody could use the bot")
    from minici.adapters.telegram_notifier import TelegramNotifier
    from minici.bot import run_bot

    notifier = TelegramNotifier(settings.telegram_token, settings.allowed_chat_ids)
    print("Bot is running. Press Ctrl+C to stop.")
    run_bot(build_app(settings, notifier), settings.telegram_token, args.interval)
    return 0


def positive_int(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minici",
        description="Run fixed checks on trusted repositories and keep the history.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    def add(
        group: argparse._SubParsersAction[argparse.ArgumentParser],
        name: str,
        handler: Handler,
        help_text: str,
    ) -> argparse.ArgumentParser:
        sub = group.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(handler=handler)
        return sub

    add(commands, "init", cmd_init, "create the database")
    add(commands, "demo", cmd_demo, "create a sample repository and register it as 'demo'")

    project = commands.add_parser("project", help="manage projects").add_subparsers(
        dest="action", metavar="<action>", required=True
    )
    p = add(project, "add", cmd_project_add, "register a trusted repository")
    p.add_argument("name")
    p.add_argument("repo_url", help="local path or URL; must match MINICI_ALLOWED_REPOS")
    p.add_argument("--branch", default="main")
    p.add_argument(
        "--step",
        action="append",
        metavar="NAME=COMMAND",
        help="a check to run, in order; repeat for several (default: ruff, mypy, pytest via uv)",
    )
    p.add_argument("--timeout", type=float, default=300, help="seconds per step (default 300)")
    add(project, "list", cmd_project_list, "list projects")
    add(project, "show", cmd_project_show, "show a project's steps").add_argument("name")
    add(project, "remove", cmd_project_remove, "remove a project and its history").add_argument(
        "name"
    )

    check = commands.add_parser("check", help="run checks").add_subparsers(
        dest="action", metavar="<action>", required=True
    )
    c = add(check, "run", cmd_check_run, "check a commit now (default: the branch head)")
    c.add_argument("name")
    c.add_argument("--commit", help="full 40-character commit hash")
    c.add_argument("--step", help="run only this step")

    run = commands.add_parser("run", help="inspect runs").add_subparsers(
        dest="action", metavar="<action>", required=True
    )
    r = add(run, "list", cmd_run_list, "list recent runs of a project")
    r.add_argument("name")
    r.add_argument("--limit", type=positive_int, default=10)
    add(run, "show", cmd_run_show, "show one run").add_argument("run_id", type=int)
    r = add(run, "logs", cmd_run_logs, "print the output of a run's steps")
    r.add_argument("run_id", type=int)
    r.add_argument("--step")

    schedule = commands.add_parser("schedule", help="automatic checks").add_subparsers(
        dest="action", metavar="<action>", required=True
    )
    s = add(schedule, "set", cmd_schedule_set, "check a project every N minutes")
    s.add_argument("name")
    s.add_argument("--every", type=positive_int, required=True, metavar="MINUTES")
    add(schedule, "off", cmd_schedule_off, "stop automatic checks").add_argument("name")
    add(schedule, "list", cmd_schedule_list, "list schedules")

    s = add(commands, "scheduler", cmd_scheduler, "run due scheduled checks in a loop")
    s.add_argument("--once", action="store_true", help="run due checks once and exit")
    s.add_argument("--interval", type=positive_int, default=30, help="seconds between checks")

    b = add(commands, "bot", cmd_bot, "run the Telegram bot and the scheduler")
    b.add_argument(
        "--interval", type=positive_int, default=30, help="seconds between schedule checks"
    )
    return parser


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 1
    settings = load_settings(environ)
    setup_logging(settings.log_level, settings.db_path.parent / "minici.log")
    try:
        app = build_app(settings)
        handler: Handler = args.handler
        return handler(app, args)
    except MiniCIError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

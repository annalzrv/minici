from __future__ import annotations

import asyncio
import functools
import html
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from minici.app import App
from minici.domain.errors import MiniCIError, ValidationError
from minici.domain.models import Run, StepStatus
from minici.formatting import run_line, run_summary, tail

log = logging.getLogger(__name__)

MAX_MESSAGE = 3900

HELP = """Mini CI
/projects - list projects
/run <project> [step] - check the branch head now
/runs <project> - recent runs
/logs <run id> [step] - output of a run
/schedule <project> <minutes|off> - automatic checks
/add <name> <repo> [branch] - register a trusted repository
/remove <name> - remove a project and its history"""

Context = ContextTypes.DEFAULT_TYPE
Handler = Callable[[Update, Context], Coroutine[Any, Any, None]]
Method = Callable[["MiniCIBot", Update, Context], Coroutine[Any, Any, None]]


def guarded(method: Method) -> Method:
    @functools.wraps(method)
    async def wrapper(self: MiniCIBot, update: Update, context: Context) -> None:
        chat = update.effective_chat
        if chat is None or chat.id not in self.allowed_chat_ids:
            log.warning("ignored a message from chat %s", chat.id if chat else None)
            if chat is not None:
                await context.bot.send_message(chat.id, "This bot is private.")
            return
        try:
            await method(self, update, context)
        except MiniCIError as exc:
            await context.bot.send_message(chat.id, f"Error: {exc}")
        except Exception:
            log.exception("bot handler %s failed", method.__name__)
            await context.bot.send_message(chat.id, "Internal error, see the logs.")

    return wrapper


def run_buttons(run: Run) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Logs", callback_data=f"logs:{run.id}"),
                InlineKeyboardButton("Re-run", callback_data=f"rerun:{run.id}"),
            ]
        ]
    )


def logs_text(run: Run, step: str | None = None) -> str:
    results = [r for r in run.results if step in (None, r.step_name)]
    if step is not None and not results:
        raise ValidationError(f"run {run.id} has no step named {step!r}")
    if step is None:
        failing = [r for r in results if r.status is not StepStatus.PASSED and r.output]
        results = failing[:1] or results[-1:]
    parts = [f"Run #{run.id}"]
    if run.error_message:
        parts.append(run.error_message)
    for result in results:
        parts.append(f"--- {result.step_name} ({result.status}) ---")
        parts.append(tail(result.output, 40) or "(no output)")
    text = "\n".join(parts)
    return text if len(text) <= MAX_MESSAGE else "...\n" + text[-MAX_MESSAGE:]


def as_code(text: str) -> str:
    return f"<pre>{html.escape(text)}</pre>"


def parse_run_id(text: str) -> int:
    try:
        return int(text.lstrip("#"))
    except ValueError:
        raise ValidationError(f"{text!r} is not a run id") from None


class MiniCIBot:
    def __init__(self, app: App, allowed_chat_ids: frozenset[int]):
        self.app = app
        self.allowed_chat_ids = allowed_chat_ids

    @guarded
    async def help(self, update: Update, context: Context) -> None:
        await self._reply(update, context, HELP)

    @guarded
    async def add(self, update: Update, context: Context) -> None:
        args = context.args or []
        if not 2 <= len(args) <= 3:
            raise ValidationError("usage: /add <name> <repo> [branch]")
        branch = args[2] if len(args) == 3 else "main"
        project = self.app.projects.add(args[0], args[1], branch)
        steps = ", ".join(step.name for step in self.app.projects.steps(project.name))
        await self._reply(
            update, context, f"Added {project.name} ({project.branch}) with steps: {steps}."
        )

    @guarded
    async def remove(self, update: Update, context: Context) -> None:
        args = context.args or []
        if len(args) != 1:
            raise ValidationError("usage: /remove <name>")
        self.app.projects.remove(args[0])
        await self._reply(update, context, f"Removed {args[0]} and its history.")

    @guarded
    async def projects(self, update: Update, context: Context) -> None:
        projects = self.app.projects.all()
        text = "\n".join(f"{p.name} ({p.branch})" for p in projects) or "No projects yet."
        await self._reply(update, context, text)

    @guarded
    async def run(self, update: Update, context: Context) -> None:
        args = context.args or []
        if not 1 <= len(args) <= 2:
            raise ValidationError("usage: /run <project> [step]")
        await self._check(update, context, args[0], args[1] if len(args) == 2 else None)

    @guarded
    async def runs(self, update: Update, context: Context) -> None:
        args = context.args or []
        if len(args) != 1:
            raise ValidationError("usage: /runs <project>")
        runs = self.app.runs.history(args[0], limit=10)
        await self._reply(
            update, context, "\n".join(map(run_line, runs)) or "No runs yet.", code=True
        )

    @guarded
    async def logs(self, update: Update, context: Context) -> None:
        args = context.args or []
        if not 1 <= len(args) <= 2:
            raise ValidationError("usage: /logs <run id> [step]")
        run = self.app.runs.get(parse_run_id(args[0]))
        await self._reply(
            update, context, logs_text(run, args[1] if len(args) == 2 else None), code=True
        )

    @guarded
    async def schedule(self, update: Update, context: Context) -> None:
        args = context.args or []
        if len(args) != 2:
            raise ValidationError("usage: /schedule <project> <minutes|off>")
        name, value = args
        if value == "off":
            self.app.schedules.disable(name)
            await self._reply(update, context, f"Automatic checks of {name} are off.")
            return
        if not value.isdigit():
            raise ValidationError("minutes must be a positive whole number")
        self.app.schedules.set(name, int(value))
        await self._reply(update, context, f"{name} will be checked every {value} min.")

    @guarded
    async def button(self, update: Update, context: Context) -> None:
        query = update.callback_query
        if query is None or query.data is None:
            return
        await query.answer()
        action, _, raw_id = query.data.partition(":")
        run = self.app.runs.get(parse_run_id(raw_id))
        if action == "logs":
            await self._reply(update, context, logs_text(run), code=True)
        elif action == "rerun":
            project = self.app.projects.get_by_id(run.project_id)
            await self._check(update, context, project.name, run.only_step, run.commit_sha)

    async def _check(
        self,
        update: Update,
        context: Context,
        project: str,
        step: str | None,
        commit: str | None = None,
    ) -> None:
        target = f"{project} at {commit[:10]}" if commit else project
        await self._reply(update, context, f"Checking {target}...")
        run = await asyncio.to_thread(self.app.runs.trigger, project, commit, step)
        await self._reply(update, context, run_summary(project, run), run_buttons(run), code=True)

    async def tick(self, context: Context) -> None:
        try:
            runs = await asyncio.to_thread(self.app.schedules.tick)
        except Exception:
            log.exception("scheduler tick failed")
            return
        for run in runs:
            log.info("scheduled run %d finished: %s", run.id, run.status)

    async def _reply(
        self,
        update: Update,
        context: Context,
        text: str,
        markup: InlineKeyboardMarkup | None = None,
        code: bool = False,
    ) -> None:
        chat = update.effective_chat
        assert chat is not None
        if code:
            await context.bot.send_message(
                chat.id, as_code(text), reply_markup=markup, parse_mode=ParseMode.HTML
            )
        else:
            await context.bot.send_message(chat.id, text, reply_markup=markup)

    def handlers(self) -> dict[str, Handler]:
        return {
            "start": self.help,
            "help": self.help,
            "projects": self.projects,
            "add": self.add,
            "remove": self.remove,
            "run": self.run,
            "runs": self.runs,
            "logs": self.logs,
            "schedule": self.schedule,
        }


def run_bot(app: App, token: str, tick_seconds: int = 30) -> None:
    bot = MiniCIBot(app, app.settings.allowed_chat_ids)
    application = Application.builder().token(token).concurrent_updates(True).build()
    for command, handler in bot.handlers().items():
        application.add_handler(CommandHandler(command, handler))
    application.add_handler(CallbackQueryHandler(bot.button))
    if application.job_queue is not None:
        application.job_queue.run_repeating(bot.tick, interval=tick_seconds, first=5)
    log.info("bot started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

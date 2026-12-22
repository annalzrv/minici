import html
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from minici.adapters.memory_store import MemoryStorage
from minici.adapters.telegram_notifier import NotificationError, TelegramNotifier
from minici.app import App
from minici.bot import MiniCIBot
from minici.config import Settings
from minici.domain.models import Project, Run, RunStatus, Step, StepStatus, Trigger
from minici.services.projects import ProjectService
from minici.services.runs import RunService
from minici.services.schedules import ScheduleService
from tests.fakes import FakeClock, FakeGit, FakeRunner, result

OWNER = 42
STRANGER = 7
STEPS = [Step("lint", ("ruff",), 60), Step("test", ("pytest",), 60)]


@dataclass
class FakeTelegram:
    sent: list[tuple[int, str, Any]] = field(default_factory=list)

    async def send_message(
        self, chat_id: int, text: str, reply_markup: Any = None, parse_mode: Any = None
    ) -> None:
        self.sent.append(
            (
                chat_id,
                html.unescape(text.removeprefix("<pre>").removesuffix("</pre>")),
                reply_markup,
            )
        )

    @property
    def texts(self) -> list[str]:
        return [text for _, text, _ in self.sent]


@dataclass
class FakeQuery:
    data: str
    answered: bool = False

    async def answer(self) -> None:
        self.answered = True


def update(chat_id: int = OWNER, query: FakeQuery | None = None) -> Any:
    return SimpleNamespace(effective_chat=SimpleNamespace(id=chat_id), callback_query=query)


def context(telegram: FakeTelegram, *args: str) -> Any:
    return SimpleNamespace(bot=telegram, args=list(args))


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def app(runner: FakeRunner) -> App:
    storage = MemoryStorage()
    git, clock = FakeGit(), FakeClock()
    runs = RunService(storage, git, runner, clock)
    projects = ProjectService(storage, ["/repos/"])
    projects.add("demo", "/repos/demo", "main", STEPS)
    settings = Settings(Path("unused.sqlite3"), ("/repos/",), "token", frozenset({OWNER}), "INFO")
    return App(settings, projects, runs, ScheduleService(storage, git, runs, clock))


@pytest.fixture
def bot(app: App) -> MiniCIBot:
    return MiniCIBot(app, frozenset({OWNER}))


@pytest.fixture
def telegram() -> FakeTelegram:
    return FakeTelegram()


async def test_strangers_are_refused_and_nothing_runs(
    bot: MiniCIBot, telegram: FakeTelegram, app: App
) -> None:
    await bot.run(update(STRANGER), context(telegram, "demo"))
    assert telegram.texts == ["This bot is private."]
    assert app.runs.history("demo") == []


async def test_run_reports_progress_then_the_result_with_buttons(
    bot: MiniCIBot, telegram: FakeTelegram, app: App, runner: FakeRunner
) -> None:
    runner.outcomes["pytest"] = result(StepStatus.FAILED, 1, "1 failed")
    await bot.run(update(), context(telegram, "demo"))
    started, finished = telegram.sent
    assert started[1] == "Checking demo..."
    assert finished[1].startswith("demo #1 FAILED")
    buttons = [b.callback_data for b in finished[2].inline_keyboard[0]]
    assert buttons == ["logs:1", "rerun:1"]
    assert app.runs.history("demo")[0].status is RunStatus.FAILED


async def test_logs_button_shows_the_failing_step(
    bot: MiniCIBot, telegram: FakeTelegram, runner: FakeRunner
) -> None:
    runner.outcomes["pytest"] = result(StepStatus.FAILED, 1, "AssertionError: 2 != 3")
    await bot.run(update(), context(telegram, "demo"))
    query = FakeQuery("logs:1")
    await bot.button(update(query=query), context(telegram))
    assert query.answered
    assert "--- test (failed) ---" in telegram.texts[-1]
    assert "AssertionError: 2 != 3" in telegram.texts[-1]


async def test_rerun_button_checks_the_same_commit_again(
    bot: MiniCIBot, telegram: FakeTelegram, app: App
) -> None:
    await bot.run(update(), context(telegram, "demo"))
    await bot.button(update(query=FakeQuery("rerun:1")), context(telegram))
    first, second = app.runs.history("demo")[::-1]
    assert second.commit_sha == first.commit_sha
    assert telegram.texts[-2].startswith("Checking demo at ")


async def test_user_errors_are_explained(bot: MiniCIBot, telegram: FakeTelegram) -> None:
    await bot.run(update(), context(telegram))
    await bot.run(update(), context(telegram, "ghost"))
    await bot.logs(update(), context(telegram, "abc"))
    await bot.schedule(update(), context(telegram, "demo", "soon"))
    assert telegram.texts == [
        "Error: usage: /run <project> [step]",
        "Checking ghost...",
        "Error: no project named 'ghost'",
        "Error: 'abc' is not a run id",
        "Error: minutes must be a positive whole number",
    ]


async def test_unexpected_errors_do_not_leak_details(
    bot: MiniCIBot, telegram: FakeTelegram, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode() -> None:
        raise RuntimeError("secret internals")

    monkeypatch.setattr(app.projects, "all", explode)
    await bot.projects(update(), context(telegram))
    assert telegram.texts == ["Internal error, see the logs."]


async def test_schedule_on_and_off(bot: MiniCIBot, telegram: FakeTelegram, app: App) -> None:
    await bot.schedule(update(), context(telegram, "demo", "15"))
    [(_, schedule)] = app.schedules.all()
    assert schedule.every_minutes == 15 and schedule.enabled
    await bot.schedule(update(), context(telegram, "demo", "off"))
    [(_, schedule)] = app.schedules.all()
    assert not schedule.enabled


async def test_runs_and_projects_lists(bot: MiniCIBot, telegram: FakeTelegram) -> None:
    await bot.projects(update(), context(telegram))
    await bot.run(update(), context(telegram, "demo"))
    await bot.runs(update(), context(telegram, "demo"))
    assert telegram.texts[0] == "demo (main)"
    assert telegram.texts[-1].startswith("#1    passed")


def scheduled_run(trigger: Trigger) -> Run:
    return Run(
        1,
        1,
        "a" * 40,
        trigger,
        RunStatus.PASSED,
        FakeClock().now(),
        finished_at=FakeClock().now(),
        started_at=FakeClock().now(),
    )


def test_notifier_sends_scheduled_results_only() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    notifier = TelegramNotifier("123:secret", [OWNER], client)
    project = Project(1, "demo", "/repos/demo")
    notifier.run_finished(project, scheduled_run(Trigger.MANUAL))
    notifier.run_finished(project, scheduled_run(Trigger.SCHEDULE))
    assert len(requests) == 1
    assert b"Scheduled check" in requests[0].content


def test_notifier_failure_never_contains_the_token() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    notifier = TelegramNotifier("123:secret", [OWNER], client)
    with pytest.raises(NotificationError) as exc:
        notifier.send(OWNER, "hi")
    assert "secret" not in str(exc.value)


async def test_add_and_remove_a_project_from_telegram(
    bot: MiniCIBot, telegram: FakeTelegram, app: App
) -> None:
    await bot.add(update(), context(telegram, "mine", "/repos/mine"))
    assert telegram.texts[-1] == "Added mine (main) with steps: lint, typecheck, test."
    assert [p.name for p in app.projects.all()] == ["demo", "mine"]
    await bot.add(update(), context(telegram, "evil", "/etc/secrets"))
    assert telegram.texts[-1].startswith("Error: repository '/etc/secrets' is not allowed")
    await bot.remove(update(), context(telegram, "mine"))
    assert [p.name for p in app.projects.all()] == ["demo"]


async def test_strangers_cannot_add_projects(
    bot: MiniCIBot, telegram: FakeTelegram, app: App
) -> None:
    await bot.add(update(STRANGER), context(telegram, "mine", "/repos/mine"))
    assert telegram.texts == ["This bot is private."]
    assert [p.name for p in app.projects.all()] == ["demo"]

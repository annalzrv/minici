from __future__ import annotations

import html
from collections.abc import Iterable

import httpx

from minici.domain.errors import MiniCIError
from minici.domain.models import Project, Run, Trigger
from minici.formatting import run_summary

API = "https://api.telegram.org"


class NotificationError(MiniCIError):
    pass


class TelegramNotifier:
    def __init__(
        self,
        token: str,
        chat_ids: Iterable[int],
        client: httpx.Client | None = None,
        timeout_s: float = 10,
    ):
        self._url = f"{API}/bot{token}/sendMessage"
        self.chat_ids = tuple(chat_ids)
        self.client = client or httpx.Client(timeout=timeout_s)

    def run_finished(self, project: Project, run: Run) -> None:
        if run.trigger is not Trigger.SCHEDULE:
            return
        text = f"<pre>{html.escape('Scheduled check\n' + run_summary(project.name, run))}</pre>"
        for chat_id in self.chat_ids:
            self.send(chat_id, text)

    def send(self, chat_id: int, text: str) -> None:
        try:
            response = self.client.post(
                self._url, json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise NotificationError(f"telegram request failed: {type(exc).__name__}") from None

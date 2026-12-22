from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    db_path: Path
    allowed_repo_prefixes: tuple[str, ...]
    telegram_token: str | None
    allowed_chat_ids: frozenset[int]
    log_level: str


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _expand(prefix: str) -> str:
    return prefix if "://" in prefix else os.path.expanduser(prefix)


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    if environ is None:
        load_dotenv()
        environ = os.environ
    return Settings(
        db_path=Path(environ.get("MINICI_DB", "data/minici.sqlite3")),
        allowed_repo_prefixes=tuple(
            _expand(p) for p in _split(environ.get("MINICI_ALLOWED_REPOS", ""))
        ),
        telegram_token=environ.get("TELEGRAM_BOT_TOKEN") or None,
        allowed_chat_ids=frozenset(
            int(x) for x in _split(environ.get("MINICI_ALLOWED_CHAT_IDS", ""))
        ),
        log_level=environ.get("MINICI_LOG_LEVEL", "INFO").upper(),
    )

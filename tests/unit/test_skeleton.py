from pathlib import Path

import pytest

from minici import __version__
from minici.cli import main
from minici.config import load_settings


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help_and_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 1
    assert "usage: minici" in capsys.readouterr().out


def test_settings_parse_lists_from_environment() -> None:
    settings = load_settings(
        {
            "MINICI_ALLOWED_REPOS": "/tmp/repos/, ~/code/, https://github.com/example/",
            "MINICI_ALLOWED_CHAT_IDS": "123, 456",
        }
    )
    assert settings.allowed_repo_prefixes == (
        "/tmp/repos/",
        str(Path.home() / "code") + "/",
        "https://github.com/example/",
    )
    assert settings.allowed_chat_ids == frozenset({123, 456})
    assert settings.telegram_token is None

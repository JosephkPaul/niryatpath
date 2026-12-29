"""The copy of the live accounts on a laptop, without Docker and without a database."""

from __future__ import annotations

import importlib
import os
import subprocess
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytest.importorskip("psycopg")

ROOT = Path(__file__).parents[3]
ADDRESS = "postgresql://owner:secret-key@ep-red-sun-123.aws.neon.tech/neondb"
KEYS = {"DATABASE_URL": ADDRESS, "BACKUP_PASSWORD": "password-of-the-backups"}


@pytest.fixture
def backup(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("live_backup")


def test_the_copy_is_the_same_as_at_github(backup: ModuleType) -> None:
    """Otherwise docs/live.md could not bring both back in the same way."""
    workflow = (ROOT / ".github/workflows/live-backup.yml").read_text("utf-8")
    for part in ("-aes-256-cbc -pbkdf2 -iter 600000", "--format custom --no-owner"):
        assert part in workflow
        assert part in backup.COPY
    for table in ("ref_*", "search_*", "file_passages", "sign_in_codes"):
        assert f'--exclude-table-data "{table}"' in workflow
        assert f"--exclude-table-data {table}" in backup.COPY.replace('"', "")


def test_keys_are_neither_in_the_command_nor_in_an_error(
    backup: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(command: list[str], **options: Any) -> subprocess.CompletedProcess[bytes]:
        assert not any(key in part for key in KEYS.values() for part in command)
        assert KEYS.items() <= options["env"].items()
        return subprocess.CompletedProcess(command, 1, b"", f"cannot reach {ADDRESS}".encode())

    monkeypatch.setattr(subprocess, "run", refuse)
    with pytest.raises(RuntimeError, match="cannot reach …"):
        backup.in_container(backup.COPY, KEYS)


def test_only_a_whole_copy_is_kept(
    backup: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    accounts = "3"

    def work(
        command: str, keys: dict[str, str], source: Path | None = None, target: Path | None = None
    ) -> str:
        if target:
            target.write_bytes(b"Salted__")
        return accounts

    monkeypatch.setattr(backup, "in_container", work)
    old = tmp_path / "niryatpath-2026-01-01-0100.backup"
    old.touch()
    os.utime(old, (time.time() - 15 * 86_400,) * 2)

    copy, count = backup.back_up(ADDRESS, "password", tmp_path)
    assert (count, list(tmp_path.iterdir())) == (3, [copy])

    accounts = "0"  # a second try within the same minute must not take the good copy away
    with pytest.raises(RuntimeError, match="no account"):
        backup.back_up(ADDRESS, "password", tmp_path)
    assert list(tmp_path.iterdir()) == [copy]

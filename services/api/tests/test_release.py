"""The release workflow. Nobody can try it without an AWS account, so these tests check its commands from here."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from niryat_api.database.migrate import upgrade
from niryat_api.database.session import Database
from niryat_api.settings import Settings
from sqlalchemy import text

ROOT = Path(__file__).parents[3]


def commands(step: str) -> str:
    """What one step of the workflow runs."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/cloud-release.yml").read_text(encoding="utf-8"))
    steps = [found for job in workflow["jobs"].values() for found in job["steps"]]
    [run] = [found["run"] for found in steps if found.get("name") == step]
    return str(run)


def test_the_database_step_names_a_region(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """boto3 reads AWS_DEFAULT_REGION and ignores AWS_REGION. Lambda sets both, "docker run" only what we hand over."""
    boto3 = pytest.importorskip("boto3")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "none"))
    for name in ("AWS_REGION", "AWS_DEFAULT_REGION"):
        monkeypatch.delenv(name, raising=False)
    for name in re.findall(r"-e (AWS_\w+)", commands("Prepare the database")):
        monkeypatch.setenv(name, "ap-southeast-1")
    assert boto3.session.Session().client("ssm").meta.region_name == "ap-southeast-1"


async def test_an_older_version_accepts_a_newer_database(tmp_path: Path) -> None:
    """To go back, a person releases an older version. A migration that came later must not stop it."""
    database = Database(Settings(_env_file=None, environment="test", state_dir=tmp_path))
    await upgrade(database)
    async with database.engine.begin() as connection:
        await connection.execute(text("UPDATE alembic_version SET version_num = 'tomorrow'"))
    await upgrade(database)
    async with database.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "tomorrow"
    await database.close()

"""Checks the bundle with the real Databricks CLI against a workspace that only pretends. No account is needed."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from fake_workspace import fake_workspace

LAKEHOUSE = Path(__file__).parents[1]
CACHE = LAKEHOUSE / ".databricks"  # git ignores it
CLI = shutil.which("databricks") or shutil.which(
    "databricks", path=str(LAKEHOUSE.parent / ".tools" / "databricks")
)
pytestmark = pytest.mark.skipif(CLI is None, reason="needs the Databricks CLI")

RESOURCES = {
    "alerts.cost",
    "apps.console",
    "dashboards.markets",
    "experiments.assistant",
    "genie_agents.trade_deal",
    "jobs.evaluate",
    "jobs.govern",
    "jobs.refresh",
    "jobs.search",
    "pipelines.lakehouse",
    "schemas.bronze",
    "schemas.gold",
    "schemas.ops",
    "schemas.silver",
    "volumes.documents",
    "volumes.exports",
    "volumes.landing",
}


def bundle(command: str, target: str) -> tuple[str, str]:
    # Not the state of a real deployment. The CLI wants the folder inside the bundle.
    CACHE.mkdir(exist_ok=True)
    with fake_workspace() as (address, _), tempfile.TemporaryDirectory(dir=CACHE) as state:
        environment = {
            **os.environ,
            "DATABRICKS_HOST": address,
            "DATABRICKS_TOKEN": "only-for-the-pretend-workspace",
            "DATABRICKS_CONFIG_FILE": os.devnull,
            "DATABRICKS_CONFIG_PROFILE": "",
            "DATABRICKS_BUNDLE_TMP": state,
        }
        assert CLI is not None
        done = subprocess.run(  # noqa: S603 - a fixed program with fixed arguments
            [CLI, "bundle", command, "--target", target],
            cwd=LAKEHOUSE,
            env=environment,
            capture_output=True,
            encoding="utf-8",
            timeout=300,
        )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout, done.stderr


@pytest.mark.parametrize("target", ["dev", "staging", "prod"])
def test_the_bundle_is_valid(target: str) -> None:
    out, err = bundle("validate", target)
    messages = re.findall(r"^(?:Warning|Error|Recommendation): (.*)$", out + err, re.MULTILINE)
    # The source code of the app and the wheels appear when the bundle is built.
    generated = ("app/build", "dist/*.whl")
    assert [text for text in messages if not any(path in text for path in generated)] == []


def test_a_first_deployment_creates_everything() -> None:
    out, _ = bundle("plan", "dev")
    created = set(re.findall(r"^create (\w+\.\w+)", out, re.MULTILINE))
    assert created == RESOURCES
    assert (LAKEHOUSE / "app" / "build" / "niryat_console" / "app.py").is_file()
    wheels = {f"../dist/{path.name}" for path in (LAKEHOUSE / "dist").glob("*.whl")}
    requirements = (LAKEHOUSE / "labs" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert wheels == {line for line in requirements if not line.startswith("#")}, (
        "the labs install these files"
    )

"""The release workflow. Nobody can try it without an AWS account, so these tests check its commands from here."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from niryat_api.database.migrate import upgrade
from niryat_api.database.session import Database
from niryat_api.settings import Settings
from sqlalchemy import text

ROOT = Path(__file__).parents[3]


def commands(step: str, key: str = "run") -> str:
    """What one step of the workflow runs, or when it runs (``if``)."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/cloud-release.yml").read_text(encoding="utf-8"))
    steps = [found for job in workflow["jobs"].values() for found in job["steps"]]
    [value] = [found[key] for found in steps if found.get("name") == step]
    return str(value)


#: Writes down what it is asked and gives the prepared answer. No answer means: AWS does not know this thing.
PRETEND_AWS = """#!{python}
import json, os, sys
asked = " ".join(sys.argv[1:])
with open("asked.txt", "a") as notes:
    notes.write(asked + chr(10))
answers = json.loads(os.environ["ANSWERS"])
found = [answer for start, answer in answers.items() if asked.startswith(start)]
sys.exit(254) if not found else print(found[0])
"""


def run_step(step: str, folder: Path, answers: dict[str, str], **variables: str) -> list[str]:
    """Runs a step as GitHub does, with a pretend AWS. Returns what it asked AWS to do."""
    if sys.platform == "win32":
        pytest.skip("the release runs on Linux")
    program = folder / "bin" / "aws"
    program.parent.mkdir(exist_ok=True)
    program.write_text(PRETEND_AWS.replace("{python}", sys.executable), encoding="utf-8")
    (program.parent / "sleep").write_text("#!/bin/sh\n", encoding="utf-8")
    for file in program.parent.iterdir():
        file.chmod(0o755)
    environment = {
        "PATH": f"{program.parent}:{os.environ['PATH']}",
        "ANSWERS": json.dumps(answers),
        **variables,
    }
    subprocess.run(["bash", "-e", "-c", commands(step)], cwd=folder, env=environment, check=True)  # noqa: S603, S607
    return (folder / "asked.txt").read_text(encoding="utf-8").splitlines()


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


def test_the_registry_keeps_what_a_release_marks(tmp_path: Path) -> None:
    """Without a mark of its own, the image of the running version would leave the registry after a few plans."""
    answers = {
        "ecr describe-images --repository-name niryat/tasks": "marked before",
        "ecr batch-get-image --repository-name niryat/api --image-ids imageDigest=sha256:1": "{}",
        "ecr put-image": "live-abc",
    }
    images = "1.dkr.ecr.eu-west-1.amazonaws.com/niryat/api@sha256:1 1.dkr.ecr.eu-west-1.amazonaws.com/niryat/tasks@sha256:2"
    asked = run_step("Keep the images of this release", tmp_path, answers, IMAGES=images, GITHUB_SHA="abc")
    [mark] = [line for line in asked if line.startswith("ecr put-image")]
    assert mark.startswith(
        "ecr put-image --repository-name niryat/api --image-tag live-abc --image-digest sha256:1"
    )
    bootstrap = (ROOT / "infra/aws/bootstrap/main.tf").read_text(encoding="utf-8")
    assert re.findall(r'tagPrefixList = \["(.+?)"\]', bootstrap) == ["live-"]


def test_only_the_live_version_costs_money(tmp_path: Path) -> None:
    """The price of SNAP_START counts for each version that exists, and every release publishes one."""
    answers = {
        "lambda get-alias --function-name niryat-prod-api": "12",
        "lambda list-versions-by-function --function-name niryat-prod-api": "10\t11",
        "lambda delete-function": "",
    }
    asked = run_step("Delete the pictures of older versions", tmp_path, answers)
    assert "SnapStart.ApplyOn=='PublishedVersions' && Version!='$LATEST' && Version!='12'" in asked[1]
    assert asked[2:] == [
        f"lambda delete-function --function-name niryat-prod-api --qualifier {n}" for n in (10, 11)
    ]


#: Works for three seconds, unless somebody stops it.
PRETEND_TOFU = """#!{python}
import signal, sys, time
signal.signal(signal.SIGINT, lambda *_: sys.exit("stopped"))
print("started", flush=True)
time.sleep(3)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the release runs on Linux")
def test_a_stopped_release_stops_and_goes_back(tmp_path: Path) -> None:
    """GitHub sends the signal only to the first process of a step. OpenTofu must not go on changing AWS after that."""
    program = tmp_path / "tofu"
    program.write_text(PRETEND_TOFU.replace("{python}", sys.executable), encoding="utf-8")
    program.chmod(0o755)
    (tmp_path / "step.sh").write_text(commands("Change the infrastructure"), encoding="utf-8")
    step = subprocess.Popen(
        ["bash", "-e", "step.sh"],  # noqa: S607
        cwd=tmp_path,
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert step.stdout is not None and step.stdout.readline() == "started\n"
    step.send_signal(signal.SIGINT)
    assert step.communicate()[0] == "stopped\n"
    assert "cancelled()" in commands("Go back to the version before", "if")

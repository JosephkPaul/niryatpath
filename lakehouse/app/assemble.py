"""Puts the console into one folder with its dependencies: a Databricks App starts from a folder of source code.

``databricks bundle deploy`` runs this. The content of ``build`` is generated, so it is not in git. The empty folder is,
because the CLI looks for it before it runs this.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = Path(__file__).resolve().parent / "build"
PACKAGES = ("services/console/src/niryat_console", "packages/tradecore/src/tradecore")

BUILD.mkdir(exist_ok=True)
for old in BUILD.iterdir():
    if old.is_dir():
        shutil.rmtree(old)
    elif old.name != ".gitkeep":
        old.unlink()
for package in PACKAGES:
    shutil.copytree(ROOT / package, BUILD / Path(package).name, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(ROOT / "evals" / "reports", BUILD / "reports")
# The same versions as everywhere else, from uv.lock. Our own packages are folders here.
export = ["uv", "export", "--frozen", "--package", "niryat-console", "--extra", "databricks", "--no-dev"]
quiet = ["--no-emit-workspace", "--no-hashes", "--no-annotate", "--no-header", "--quiet"]
listed = subprocess.run([*export, *quiet], cwd=ROOT, check=True, capture_output=True, encoding="utf-8").stdout  # noqa: S603
packages = [line for line in listed.splitlines() if line and not line.startswith("#")]
# With a requirements.txt, Databricks takes Python 3.11. Without it, and with a pyproject.toml and a uv.lock, it uses uv
# and the Python that we ask for.
project = [
    "[project]",
    'name = "niryat-console-app"',
    'version = "0.1.0"',
    'requires-python = "==3.12.*"',
    f"dependencies = {json.dumps(packages, indent=2)}",
    "[tool.uv]",
    "package = false",
]
(BUILD / "pyproject.toml").write_text("\n".join(project) + "\n", encoding="utf-8")
subprocess.run(["uv", "lock", "--quiet", "--project", str(BUILD)], cwd=BUILD, check=True)  # noqa: S603, S607
print(f"{BUILD} is ready.")

"""Puts the console into one folder with its dependencies: a Databricks App starts from a folder of source code.

``databricks bundle deploy`` runs this. The folder ``build`` is generated, so it is not in git.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = Path(__file__).resolve().parent / "build"
PACKAGES = ("services/console/src/niryat_console", "packages/tradecore/src/tradecore")

shutil.rmtree(BUILD, ignore_errors=True)
for package in PACKAGES:
    shutil.copytree(ROOT / package, BUILD / Path(package).name, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(ROOT / "evals" / "reports", BUILD / "reports")
# The same versions as everywhere else, from uv.lock. Our own packages are folders here.
export = ["uv", "export", "--frozen", "--package", "niryat-console", "--extra", "databricks", "--no-dev"]
quiet = ["--no-emit-workspace", "--no-hashes", "--no-annotate", "--no-header", "--quiet"]
subprocess.run([*export, *quiet, "--output-file", str(BUILD / "requirements.txt")], cwd=ROOT, check=True)  # noqa: S603
print(f"{BUILD} is ready.")

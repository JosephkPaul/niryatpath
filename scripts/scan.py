"""Looks for known security problems with four open tools and prints one table. CI runs the same script.

    uv run python scripts/scan.py             # all of them, about a minute
    uv run python scripts/scan.py libraries   # only the ones with this word in their name

A finding that is no problem here is written down below with its reason. A list of exceptions that everybody can read is better
than a scanner that nobody looks at any more, because it always complains.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: From the folder of tools on a laptop, or from the path in CI.
UV = str(tool) if (tool := ROOT / ".tools/uv/Scripts/uv.exe").exists() else "uv"
NODE = ROOT / ".tools/node"

#: Findings of Semgrep that are no problem here: the rule, the files where that is so, and why. Elsewhere the rule still counts.
ACCEPTED_FINDINGS = [
    ("aws-lambda-x-ray-tracing-not-active", "infra/aws/", "tracing costs money, and stage 4 is not online"),
    ("aws-cloudwatch-log-group-unencrypted", "infra/aws/", "AWS encrypts it, an own key costs money"),
    ("aws-lambda-environment-unencrypted", "infra/aws/", "the same"),
    ("aws-insecure-cloudfront-distribution-tls-version", "infra/aws/", "only an own domain has a choice"),
    ("missing-user", "services/rules-engine/Dockerfile", "the stage for Lambda, where AWS chooses the user"),
    # Tables and columns cannot be parameters in SQL. All of them are constants of the code, and values are parameters.
    ("avoid-sqlalchemy-text", "services/api/src/niryat_api/search/postgres.py", "constants"),
    ("formatted-sql-query", "packages/tradecore/src/tradecore/marts.py", "constants"),
    ("formatted-sql-query", "services/console/src/niryat_console/warehouse.py", "constants"),
    ("sqlalchemy-execute-raw-query", "packages/tradecore/src/tradecore/marts.py", "constants"),
    ("sqlalchemy-execute-raw-query", "services/console/src/niryat_console/warehouse.py", "constants"),
    ("sqlalchemy-execute-raw-query", "scripts/live_setup.py", "quoted with psycopg.sql"),
    ("detect-non-literal-regexp", "edge/", "the changing part is a constant of the code"),
    ("dynamic-urllib-use-detected", "scripts/", "the address comes from the developer who starts it"),
    ("react-insecure-request", "web/e2e-live/", "a server on this computer"),
    ("python37-compatibility-importlib2", "", "we need Python 3.12 anyway"),
    (
        "uv-missing-dependency-cooldown",
        "pyproject.toml",
        "Dependabot waits seven days, and the lock file has hashes",
    ),
]
#: Known weak spots of libraries without a better version, and why they cannot be used against us.
ACCEPTED_ADVISORIES = {
    "CVE-2026-137940": "Pillow: only its module ImageMath, which nobody here calls",
}


@dataclass(frozen=True, slots=True)
class Scan:
    name: str
    command: Sequence[str]
    folder: Path = ROOT
    #: Picks the open problems out of the output. Without it, the exit code decides.
    problems: Callable[[str], list[str]] | None = None


def open_findings(output: str) -> list[str]:
    """The findings of Semgrep that are not in our list."""
    report = json.loads(output)
    found = [
        (one["check_id"], Path(one["path"]).as_posix(), one["start"]["line"]) for one in report["results"]
    ]
    broken = [
        f"{error['type']}: {error['message']}"[:300]
        for error in report["errors"]
        if error["level"] == "error"
    ]
    return broken + [
        f"{path}:{line}  {rule}"
        for rule, path, line in found
        if not any(
            rule.endswith(f".{name}") and path.startswith(place) for name, place, _ in ACCEPTED_FINDINGS
        )
    ]


def scans(requirements: Path) -> list[Scan]:
    tool = (UV, "tool", "run")
    ignored = [f"--ignore-vuln={advisory}" for advisory in ACCEPTED_ADVISORIES]
    return [
        # Workflows can write to the repository and to the live app, so a mistake there counts more than one in the code.
        Scan("workflows (zizmor)", (*tool, "zizmor@1.33.1", "--offline", "--quiet", ".github")),
        Scan(
            "code (semgrep)",
            (
                *tool,
                "semgrep@1.190.0",
                "scan",
                "--config=p/default",
                "--metrics=off",
                "--quiet",
                "--json",
                ".",
            ),
            problems=open_findings,
        ),
        # Tools for development never reach the live app, so only the libraries that do are a reason to stop.
        *(
            Scan(
                f"libraries of {folder} (npm)",
                ("npm", "audit", "--omit=dev", "--audit-level=low"),
                ROOT / folder,
            )
            for folder in ("web", "edge")
        ),
        Scan(
            "libraries of the API (pip-audit)",
            (*tool, "pip-audit@2.10.1", "--requirement", str(requirements), "--disable-pip", *ignored),
        ),
    ]


def environment() -> dict[str, str]:
    path = os.environ.get("PATH", "")
    return os.environ | {"PATH": f"{NODE}{os.pathsep}{path}" if NODE.exists() else path, "PYTHONUTF8": "1"}


def run(scan: Scan) -> tuple[Scan, bool, float, str]:
    started = time.monotonic()
    env = environment()
    program = shutil.which(scan.command[0], path=env["PATH"]) or scan.command[0]
    done = subprocess.run(
        (program, *scan.command[1:]),
        cwd=scan.folder,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    seconds = time.monotonic() - started
    if scan.problems and done.returncode == 0:
        found = scan.problems(done.stdout)
        return scan, not found, seconds, "\n".join(found)
    return scan, done.returncode == 0, seconds, f"{done.stdout}\n{done.stderr}".strip()


def main() -> int:
    wanted = sys.argv[1:]
    # The tools draw frames that an old Windows terminal has no letters for.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    with tempfile.TemporaryDirectory() as folder:
        requirements = Path(folder) / "requirements.txt"
        export = (
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-workspace",
            "--package=niryat-api",
            "--extra=postgres",
        )
        subprocess.run([UV, *export, "--quiet", f"--output-file={requirements}"], cwd=ROOT, check=True)
        chosen = [
            scan for scan in scans(requirements) if not wanted or any(word in scan.name for word in wanted)
        ]
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(run, chosen))
    for scan, passed, seconds, output in results:
        print(f"{'ok  ' if passed else 'FAIL'} {seconds:5.0f} s  {scan.name}")
        if not passed:
            print(output)
    return 0 if results and all(passed for _, passed, _, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())

"""Runs every automatic check of this repository with one command and prints one table.

    .\\check.cmd                 # everything: style, types, tests, the whole app in a browser, the local model
    .\\check.cmd --quick         # style, types and tests without a running app
    .\\check.cmd --no-model      # leave out what needs Ollama
    .\\check.cmd browser         # only the checks with this word in their name

It starts its own rules engine and its own app on free ports with an empty database, so a running demo is not touched.
The logs are in ``var/check``. CI runs the same commands, see ``.github/workflows/ci.yml``.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "var" / "check"
WINDOWS = os.name == "nt"
PYTHON = sys.executable
NPM = "npm.cmd" if WINDOWS else "npm"
MAVEN = str(ROOT / "services/rules-engine" / ("mvnw.cmd" if WINDOWS else "mvnw"))
JAR = ROOT / "services/rules-engine/target/rules-engine.jar"
OLLAMA = "http://127.0.0.1:11434"
#: Search vectors by fingerprint. The demo and every check can use the same files.
VECTORS = "index"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    commands: Sequence[Sequence[str]]
    folder: Path = ROOT
    env: dict[str, str] = field(default_factory=dict)
    minutes: float = 10


@dataclass(frozen=True, slots=True)
class Outcome:
    name: str
    passed: bool
    seconds: float
    last_line: str


def environment(extra: dict[str, str]) -> dict[str, str]:
    """No settings of the caller, because a check has to give the same result on every computer."""
    kept = {name: value for name, value in os.environ.items() if not name.startswith("NIRYAT_")}
    node = ROOT / ".tools" / "node"
    path = f"{node}{os.pathsep}{kept.get('PATH', '')}" if node.exists() else kept.get("PATH", "")
    return kept | {"PATH": path, "PYTHONUTF8": "1", "NO_COLOR": "1"} | extra


def stop(process: subprocess.Popen[bytes] | asyncio.subprocess.Process) -> None:
    """A test runner starts processes of its own, so stop the whole tree. Only used for what this script started."""
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
    else:
        process.kill()


def last_line(log: Path) -> str:
    lines = [line.strip() for line in log.read_text("utf-8", errors="replace").splitlines() if line.strip()]
    return lines[-1][:110] if lines else ""


async def run(check: Check) -> Outcome:
    log = LOGS / f"{check.name.replace(' ', '-')}.log"
    started = time.monotonic()
    passed = True
    with log.open("wb") as output:
        for command in check.commands:
            process = await asyncio.create_subprocess_exec(
                shutil.which(command[0], path=environment({})["PATH"]) or command[0],
                *command[1:],
                cwd=check.folder,
                env=environment(check.env),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=output,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                passed = await asyncio.wait_for(process.wait(), check.minutes * 60) == 0
            except TimeoutError:
                stop(process)
                output.write(f"\nStopped after {check.minutes:g} minutes.".encode())
                passed = False
            if not passed:
                break
    outcome = Outcome(check.name, passed, time.monotonic() - started, last_line(log))
    print(
        f"{'ok  ' if passed else 'FAIL'} {outcome.seconds:6.0f} s  {check.name}: {outcome.last_line}",
        flush=True,
    )
    return outcome


async def run_all(checks: Sequence[Check], at_once: int) -> list[Outcome]:
    slots = asyncio.Semaphore(at_once)

    async def one(check: Check) -> Outcome:
        async with slots:
            return await run(check)

    return list(await asyncio.gather(*(one(check) for check in checks)))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:  # noqa: S310 - only addresses of this computer
            return bool(response.status == 200)
    except (urllib.error.URLError, OSError):
        return False


class Servers:
    """The programs that this script started. They stop with it, whatever happens."""

    def __init__(self) -> None:
        self._running: list[subprocess.Popen[bytes]] = []

    def start(self, name: str, command: Sequence[str], env: dict[str, str], ready: str) -> None:
        log = LOGS / f"{name}.log"
        with log.open("wb") as output:
            process = subprocess.Popen(
                command, cwd=ROOT, env=environment(env), stdout=output, stderr=subprocess.STDOUT
            )
        self._running.append(process)
        until = time.monotonic() + 180
        while not answers(ready):
            if process.poll() is not None or time.monotonic() > until:
                raise RuntimeError(f"{name} did not start, see {log}")
            time.sleep(0.5)

    def stop(self) -> None:
        for process in self._running:
            stop(process)
        for process in self._running:
            process.wait()


def static_checks(web: Path) -> list[Check]:
    api = LOGS / "openapi.json"
    same_api = (
        "import json, sys; a, b = (json.load(open(p, encoding='utf-8')) for p in sys.argv[1:]);"
        "print('The API description is current.') if a == b else sys.exit('Run: niryat openapi web/openapi.json')"
    )
    return [
        Check("python style", [["ruff", "format", "--check", "."], ["ruff", "check", "."]]),
        Check("python types", [["mypy", "packages", "services/api"]]),
        Check(
            "api description",
            [
                [PYTHON, "-m", "niryat_api.cli", "openapi", str(api)],
                [PYTHON, "-c", same_api, str(api), "web/openapi.json"],
            ],
        ),
        Check("python tests", [[PYTHON, "-m", "pytest", "-q", "-n", "3"]], minutes=20),
        Check(
            "rules engine tests",
            [[MAVEN, "-q", "-B", "-ntp", "verify"]],
            ROOT / "services/rules-engine",
            minutes=15,
        ),
        Check(
            "web",
            [
                [NPM, "run", "check"],
                [NPM, "test"],
                [NPM, "run", "build", "--", "--outDir", str(web), "--emptyOutDir"],
            ],
            ROOT / "web",
        ),
    ]


def app_env(state: Path, web: Path, engine: str, provider: str) -> dict[str, str]:
    """The settings of an app with an empty database. Only the search vectors stay, because they take minutes to compute.

    Their file names contain a fingerprint of the texts and the model, so an old file is never used for new texts.
    """
    for old in state.iterdir() if state.exists() else ():
        if old.name != VECTORS:
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    (state / VECTORS).mkdir(parents=True, exist_ok=True)
    for made in (ROOT / "var" / VECTORS).glob("*.npy"):
        if not (state / VECTORS / made.name).exists():
            shutil.copyfile(made, state / VECTORS / made.name)
    return {
        "NIRYAT_STATE_DIR": str(state),
        "NIRYAT_WEB_DIST": str(web),
        "NIRYAT_RULES_ENGINE_URL": engine,
        "NIRYAT_LLM_PROVIDER": provider,
    }


def start_app(servers: Servers, name: str, env: dict[str, str]) -> str:
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    servers.start(name, [PYTHON, "-m", "niryat_api.cli", "serve", "--port", str(port)], env, f"{url}/readyz")
    return url


def start_engine(servers: Servers) -> str:
    """From a copy, because Windows locks a running jar and the next build would fail."""
    jar = LOGS / "rules-engine.jar"
    shutil.copyfile(JAR, jar)
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    command = [
        "java",
        "-XX:TieredStopAtLevel=1",
        "-jar",
        str(jar),
        "--server.address=127.0.0.1",
        f"--server.port={port}",
    ]
    servers.start("engine", command, {}, f"{url}/actuator/health/readiness")
    return url


def system_checks(engine: str, app: str, env: dict[str, str]) -> list[Check]:
    """The whole app without a language model: the same answers every time."""
    evaluation = ["evaluate", "--name", "check", "--out", str(LOGS), "--gate", "evals/thresholds.yaml"]
    contract = ["-m", "pytest", "-q", "services/api/tests/test_engine_contract.py"]
    own_state = env | {"NIRYAT_STATE_DIR": str(LOGS / "state-evaluation")}
    return [
        Check("engine contract", [[PYTHON, *contract]], env={"NIRYAT_TEST_ENGINE_URL": engine}),
        Check("answer quality", [[PYTHON, "-m", "niryat_api.cli", *evaluation]], env=own_state),
        Check(
            "browser journeys",
            [[NPM, "run", "e2e", "--", "--trace", "off", "--reporter=line"]],
            ROOT / "web",
            {"NIRYAT_URL": app},
            minutes=15,
        ),
    ]


def model_checks(app: str) -> list[Check]:
    """The same app with the local model: words of its own, speech, photos and documents."""
    tests = ["-m", "pytest", "-q", "services/api/tests/test_whole_app.py"]
    return [Check("local model", [[PYTHON, *tests]], env={"NIRYAT_TEST_APP_URL": app}, minutes=20)]


async def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("only", nargs="*", help="Run the checks with one of these words in their name")
    parser.add_argument("--quick", action="store_true", help="Leave out the checks that need a running app")
    parser.add_argument("--no-model", action="store_true", help="Leave out the checks that need Ollama")
    options = parser.parse_args()

    LOGS.mkdir(parents=True, exist_ok=True)
    web = LOGS / "web"
    started = time.monotonic()

    def pick(checks: Sequence[Check]) -> list[Check]:
        """The checks whose name has one of the words of the command line, or all of them."""
        return [
            check for check in checks if not options.only or any(word in check.name for word in options.only)
        ]

    outcomes = await run_all(pick(static_checks(web)), at_once=3)

    servers = Servers()
    try:
        if not options.quick:
            if not web.exists():
                shutil.copytree(ROOT / "web/dist", web)
            engine = start_engine(servers)
            env = app_env(LOGS / "state", web, engine, "offline")
            if wanted := pick(system_checks("", "", {})):
                app = start_app(servers, "app", env)
                names = {check.name for check in wanted}
                real = [check for check in system_checks(engine, app, env) if check.name in names]
                outcomes += await run_all(real, at_once=2)
            if options.no_model or not answers(f"{OLLAMA}/api/version"):
                print("--         The checks with the local model were left out.")
            elif pick(model_checks("")):
                env = app_env(LOGS / "state-model", web, engine, "ollama")
                outcomes += await run_all(model_checks(start_app(servers, "app-with-model", env)), at_once=1)
    finally:
        servers.stop()

    failed = [outcome.name for outcome in outcomes if not outcome.passed]
    minutes = (time.monotonic() - started) / 60
    print(f"\n{len(outcomes) - len(failed)} of {len(outcomes)} checks passed in {minutes:.1f} minutes.")
    if failed:
        print(f"Failed: {', '.join(failed)}. The logs are in {LOGS}.")
    return 1 if failed or not outcomes else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

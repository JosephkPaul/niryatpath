"""The guided command for the keys of the live version, without any provider."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

pytest.importorskip("psycopg")

ROOT = Path(__file__).parents[3]
OWNER = "postgresql://owner:p%40ss@ep-red-sun-123.c-5.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
POOL = "@ep-red-sun-123-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
ACCOUNT = "a" * 32


@pytest.fixture
def setup() -> ModuleType:
    spec = importlib.util.spec_from_file_location("live_setup", ROOT / "scripts" / "live_setup.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_addresses_of_the_database(setup: ModuleType) -> None:
    pooled = setup.database_address(OWNER)
    assert pooled == f"postgresql://owner:p%40ss{POOL}"
    assert setup.database_address(pooled) == pooled
    assert setup.database_address(pooled, pooled=False) == OWNER
    assert setup.database_address(OWNER, "niryat_edge", "a/b") == f"postgresql://niryat_edge:a%2Fb{POOL}"


def test_an_error_never_shows_the_value(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = ["", "secret-value", "good"]
    monkeypatch.setattr(setup, "getpass", lambda _: answers.pop(0))

    def check(value: str) -> str | None:
        if value != "good":
            raise OSError(f"cannot reach {value}")
        return None

    assert setup.ask("Token", check) == "good"
    assert "secret-value" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "typed",
    [
        "\x16made-up-key",
        "\ufeffmade-up\u200b-key",
        "\xe0Kmade-up-key",
        "\x00;made-up-key\xe0M",
        '"made-up-key"',
    ],
)
def test_signs_that_nobody_sees_are_taken_away(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, typed: str
) -> None:
    monkeypatch.setattr(setup, "getpass", lambda _: typed)
    assert setup.ask("Key", lambda _: None, is_optional=True) == "made-up-key"


@pytest.mark.parametrize("wrong", ["made-up-\u2022\u2022\u2022", "\u0915\u0941\u0902\u091c\u0940", "\x16"])
def test_something_else_than_a_key_is_refused_and_not_shown(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], wrong: str
) -> None:
    typed = [wrong, "good"]
    sent: list[str] = []
    monkeypatch.setattr(setup, "getpass", lambda _: typed.pop(0))
    # Ctrl+V as a sign is a failed attempt and not the wish to leave the key out.
    assert setup.ask("Key", lambda value: sent.append(value), is_optional=True) == "good"
    assert sent == ["good"], "nothing wrong goes to a provider"
    printed = capsys.readouterr().out
    assert "again" in printed
    assert wrong not in printed


@pytest.mark.parametrize("check", ["cloudflare", "neon", "github"])
@pytest.mark.parametrize(
    "answer", ["<html>", "[]", '{"data": {"viewer": {"accounts": [{}]}}}', '{"usageItems": [{}]}']
)
def test_an_unknown_answer_of_a_provider_does_not_stop_the_program(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, check: str, answer: str
) -> None:
    def reply(*_: Any, **__: Any) -> httpx.Response:
        return httpx.Response(200, text=answer)

    monkeypatch.setattr(setup.httpx, "get", reply)
    monkeypatch.setattr(setup.httpx, "post", reply)
    key = "github_pat_made_up"
    problem = setup.examine(key, getattr(setup, f"check_usage_of_{check}")(ACCOUNT), is_secret=True)
    assert problem
    assert key not in problem


def test_everything_that_the_workflows_need_is_set(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    typed = {
        "1/7": "deploy-token",
        "2/7": "nak_live_1",
        "3/7": "storage-secret-0123456789",
        "4/7": "sender@gmail.com",
        "5/7": "abcd efgh ijkl mnop",
        "6/7": "ai-token",
        "7/7": OWNER,
        "1/4": "https://niryatpath-api.onrender.com/",
        "2/4": "https://niryatpath-engine.onrender.com",
        "3/4": "https://api.render.com/deploy/srv-1?key=one",
        "4/4": "https://api.render.com/deploy/srv-2?key=two",
    }
    typed["workers.dev"] = "https://niryatpath.somebody.workers.dev/"
    typed["S3 endpoint"] = "https://br-1.storage.c-5.ap-southeast-1.aws.neon.tech"
    known: dict[str, str] = {}
    order: list[str] = []
    copied: list[str] = []
    roles: list[tuple[str, str]] = []
    asked: list[str] = []

    def github(kind: str, action: str, name: str, *body: str, value: str | None = None) -> str:
        if action == "list":
            return "\n".join(order)
        assert (kind == "secret") == (value is not None), "a secret never stands in the command itself"
        known[name] = value if value is not None else body[1]
        order.append(name)
        return ""

    def answer(question: str) -> str:
        asked.append(question)
        return next((text for number, text in typed.items() if number in question), "")

    for check in ("check_deploy_token", "check_ai_token", "check_mail"):
        monkeypatch.setattr(setup, check, lambda _: lambda _: None)
    monkeypatch.setattr(setup, "check_database", lambda _: None)
    monkeypatch.setattr(setup, "let_the_worker_in", lambda *values: roles.append(values))
    monkeypatch.setattr(setup, "github", github)
    monkeypatch.setattr(setup, "sign_in_to_github", lambda: None)
    monkeypatch.setattr(setup, "copy", copied.append)
    monkeypatch.setattr(setup, "getpass", answer)
    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(sys, "argv", ["live_setup.py", ACCOUNT])
    setup.main()

    workflows = [ROOT / ".github/workflows" / f"live-{name}.yml" for name in ("release", "backup")]
    needed = re.findall(
        r"(?:secrets|vars)\.([A-Z_]+)", "".join(path.read_text("utf-8") for path in workflows)
    )
    optional = {"NEON_PROJECT_ID", "USAGE_KEY_CLOUDFLARE", "USAGE_KEY_NEON", "USAGE_KEY_GITHUB"}
    assert optional < set(needed)
    assert set(needed) - {"GITHUB_TOKEN"} - optional == set(known)
    assert order[-1] == "CLOUDFLARE_ACCOUNT_ID"
    assert roles == [(OWNER, known["DATABASE_URL_EDGE"].split(":")[2].split("@")[0])]
    assert copied[:2] == [known["EDGE_KEY"]] * 2
    assert copied[3] == known["JWT_SECRET"]
    assert copied[-1] == " ", "no key stays in the clipboard"
    assert known["MAIL_PASSWORD"] == "abcdefghijklmnop"
    printed = capsys.readouterr().out
    assert not [
        name for name, value in known.items() if value in printed and name.endswith(("KEY", "SECRET"))
    ]

    assert known["LIVE_ADDRESS"] == "https://niryatpath.somebody.workers.dev"

    # Started again after an interruption, it does not ask for what is shown only once and is safe already.
    order.remove("CLOUDFLARE_ACCOUNT_ID")
    asked.clear()
    setup.main()
    assert [question[1:4] for question in asked if "/7 " in question] == ["6/7", "7/7"]

    # New keys would stop the running app, so they need a clear word.
    before, roles[:] = dict(known), []
    with pytest.raises(SystemExit, match="new"):
        setup.main()
    assert known == before
    assert not roles
    monkeypatch.setattr(sys, "argv", ["live_setup.py", ACCOUNT, "new"])
    setup.main()
    assert known["JWT_SECRET"] != before["JWT_SECRET"]


def test_the_keys_for_the_free_services_are_checked_and_optional(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = {
        "api.cloudflare.com": {
            "data": {"viewer": {"accounts": [{"models": [{"sum": {"totalNeurons": 1240}}]}]}}
        },
        "console.neon.tech": {"project": {"compute_time_seconds": 72_000}},
        "api.github.com": {
            "usageItems": [
                {"product": "actions", "unitType": "Minutes", "grossAmount": 6.0},
                {"product": "actions", "unitType": "GigabyteHours", "grossAmount": 1.0},
                {"product": "copilot", "unitType": "Requests", "grossAmount": 9.0},
            ]
        },
    }

    def reply(url: str, **_: Any) -> httpx.Response:
        return httpx.Response(200, json=answers[httpx.URL(url).host])

    saved: dict[str, str | None] = {}

    def github(kind: str, action: str, name: str = "", *body: str, value: str | None = None) -> str:
        if kind == "api":
            return "somebody"
        assert (kind == "secret") == (value is not None), "a secret never stands in the command itself"
        assert not name.startswith("GITHUB_"), "GitHub refuses such names"
        saved[name] = value if value is not None else body[1]
        return ""

    typed: list[str] = []
    monkeypatch.setattr(setup.httpx, "get", reply)
    monkeypatch.setattr(setup.httpx, "post", reply)
    monkeypatch.setattr(setup, "github", github)
    monkeypatch.setattr(setup, "sign_in_to_github", lambda: None)
    monkeypatch.setattr(setup, "getpass", lambda _: typed.pop(0))
    monkeypatch.setattr("builtins.input", lambda _: typed.pop(0))
    monkeypatch.setattr(sys, "argv", ["live_setup.py", ACCOUNT, "usage"])
    opened: list[httpx.URL] = []
    monkeypatch.setattr(setup.webbrowser, "open", lambda url: opened.append(httpx.URL(url)))

    typed[:] = ["", "", ""]
    setup.main()
    assert saved == {}
    # The pages choose the right to read the usage, and no other one.
    assert [url.host for url in opened] == ["dash.cloudflare.com", "github.com"]
    assert json.loads(opened[0].params["permissionGroupKeys"]) == [
        {"key": "account_analytics", "type": "read"}
    ]
    assert opened[0].params["accountId"] == ACCOUNT
    assert set(opened[1].params) == {"name", "description", "expires_in", "plan"}
    assert opened[1].params["plan"] == "read"

    # A classic token could change the repositories, so it is refused.
    typed[:] = ["cloudflare-key", "ghp_classic", "github_pat_key", "quiet-moon-12345678", "napi_key"]
    setup.main()
    assert saved == {
        "USAGE_KEY_CLOUDFLARE": "cloudflare-key",
        "NEON_PROJECT_ID": "quiet-moon-12345678",
        "USAGE_KEY_NEON": "napi_key",
        "USAGE_KEY_GITHUB": "github_pat_key",
    }
    printed = capsys.readouterr().out
    for number in ("1,240 of 10,000", "20.0 of 100", "1,000 of 2,000", "classic"):
        assert number in printed
    assert not [key for key in ("cloudflare-key", "napi_key", "github_pat_key") if key in printed]


def test_logs_that_everybody_can_read_show_no_account_and_no_live_address() -> None:
    """GitHub hides secrets in a log, but not variables."""
    workflows = (ROOT / ".github/workflows").glob("live-*.yml")
    shown = {name for path in workflows for name in re.findall(r"vars\.([A-Z_]+)", path.read_text("utf-8"))}
    assert shown <= {"API_URL", "ENGINE_URL", "NEON_PROJECT_ID"}


def test_a_lost_value_is_copied_again(setup: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    typed = ["again", "Again ", ""]
    copied: list[str] = []
    monkeypatch.setattr(setup, "copy", copied.append)
    monkeypatch.setattr("builtins.input", lambda _: typed.pop(0))
    setup.hand_over("key", "?")
    assert copied == ["key"] * 3


def test_a_refusal_does_not_lose_the_value(
    setup: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sent: list[str] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        sent.append(options["input"])
        if len(sent) == 1:
            raise subprocess.CalledProcessError(4, command, stderr="please run: gh auth login")
        return subprocess.CompletedProcess(command, 0, stdout="done\n")

    monkeypatch.setattr(setup.subprocess, "run", run)
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert setup.github("secret", "set", "NAME", value="only-once") == "done"
    assert sent == ["only-once"] * 2
    printed = capsys.readouterr().out
    assert "gh auth login" in printed
    assert "only-once" not in printed


def test_one_press_of_ctrl_c_does_not_stop(setup: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    presses: list[str | type[BaseException]] = [
        KeyboardInterrupt,
        "value",
        KeyboardInterrupt,
        KeyboardInterrupt,
    ]

    def typed(_: str) -> str:
        press = presses.pop(0)
        if isinstance(press, str):
            return press
        raise press()

    monkeypatch.setattr("builtins.input", typed)
    assert setup.read("?") == "value"
    with pytest.raises(KeyboardInterrupt):
        setup.read("?")


def test_the_order_at_render_is_that_of_the_blueprint(setup: ModuleType) -> None:
    blueprint = (ROOT / "render.yaml").read_text("utf-8")
    asked = re.findall(r"- key: (\w+)\n\s+sync: false", blueprint)
    source = (ROOT / "scripts" / "live_setup.py").read_text("utf-8")
    fields = source.split("fields = {")[1].split("\n    }")[0]
    assert re.findall(r'"([A-Z_]+)":', fields) == asked

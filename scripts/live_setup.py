"""Puts the passwords and keys of the live version where they belong, see docs/live.md. Start it with live-setup.cmd.

It asks for each value, hides what you paste, checks it at its provider, and sends it to the secrets of this repository at once.
Nothing is written to a file. Started again, it leaves out what GitHub already has, and "new" asks for everything. "after" is for
the time after the first release: your own account, and the texts for everybody.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import smtplib
import subprocess
import sys
from collections.abc import Callable
from getpass import getpass
from urllib.parse import quote, urlsplit, urlunsplit

import httpx
import psycopg
from psycopg import sql

CLOUDFLARE = "https://api.cloudflare.com/client/v4/accounts"
ROLE = "niryat_edge"
Check = Callable[[str], str | None]


def database_address(owner: str, user: str = "", password: str = "", *, pooled: bool = True) -> str:
    """The address of the owner, changed to the pool of connections and to another role if there is one."""
    parts = urlsplit(owner)
    name, _, domain = (parts.hostname or "").partition(".")
    name = name.removesuffix("-pooler") + ("-pooler" if pooled else "")
    login = f"{user}:{quote(password, safe='')}" if user else parts.netloc.rpartition("@")[0]
    port = f":{parts.port}" if parts.port else ""
    return urlunsplit(parts._replace(netloc=f"{login}@{name}.{domain}{port}"))


def read(question: str, *, is_secret: bool = False) -> str:
    """Ctrl+C is also the key for copying, so one press alone does not end everything."""
    for _ in range(2):
        try:
            return (getpass if is_secret else input)(question).strip()
        except KeyboardInterrupt:
            print("\n  Press Ctrl+C once more to stop, or go on here.")
    raise KeyboardInterrupt


def insist[T](action: Callable[[], T]) -> T:
    """What you typed stays in the memory of this program until the action works."""
    while True:
        try:
            return action()
        except (OSError, psycopg.Error, subprocess.CalledProcessError) as error:
            said = str(error.stderr or "").strip() if isinstance(error, subprocess.CalledProcessError) else ""
            print(f"\n  This did not work: {said or type(error).__name__}")
            read(
                "  Your values are kept. Leave this window open, put it right, then press Enter to try again. "
            )


def ask(question: str, check: Check, *, is_secret: bool = True) -> str:
    while True:
        value = read(f"\n{question}\n> ", is_secret=is_secret).strip("'\"")
        try:
            problem = check(value) if value else "Nothing arrived. Paste it with Ctrl+V or a right click."
        except (httpx.HTTPError, psycopg.Error, OSError, smtplib.SMTPException) as error:
            # Only the kind of the error, because its text can repeat the address with the password.
            problem = f"The provider did not accept it ({type(error).__name__})."
        if not problem:
            print("  Fine.")
            return value
        print(f"  {problem} Please try again, or stop with Ctrl+C twice.")


def matches(pattern: str, problem: str) -> Check:
    return lambda value: None if re.fullmatch(pattern, value) else problem


def _status(response: httpx.Response) -> str | None:
    return None if response.is_success else f"Cloudflare refuses it (status {response.status_code})."


def check_deploy_token(account: str) -> Check:
    return lambda token: _status(
        httpx.get(
            f"{CLOUDFLARE}/{account}/workers/scripts",
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
    )


def check_ai_token(account: str) -> Check:
    return lambda token: _status(
        httpx.post(
            f"{CLOUDFLARE}/{account}/ai/run/@cf/baai/bge-small-en-v1.5",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": ["test"]},
            timeout=60,
        )
    )


def check_database(address: str) -> str | None:
    if not re.match(r"postgres(ql)?://[^:/@]+:[^@]+@[^/]+\.neon\.tech/", address):
        return "This is not the address of a database at Neon with its password."
    with psycopg.connect(database_address(address, pooled=False), connect_timeout=30) as connection:
        connection.execute("SELECT 1")
    return None


def check_mail(user: str) -> Check:
    def check(password: str) -> str | None:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as mail:
            mail.login(user, password.replace(" ", ""))
        return None

    return check


def let_the_worker_in(owner: str, password: str) -> None:
    """The role of the Worker sees only the rows of the person who is signed in."""
    with psycopg.connect(owner, connect_timeout=30) as connection:
        known = connection.execute("SELECT FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone()
        connection.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
                sql.SQL("ALTER" if known is not None else "CREATE"),
                sql.Identifier(ROLE),
                sql.Literal(password),
            )
        )


def github(*arguments: str, value: str | None = None) -> str:
    """The value goes through the standard input, so no list of running programs shows it."""
    command = ["gh", *arguments]
    return insist(
        lambda: subprocess.run(
            command, input=value, capture_output=True, text=True, check=True
        ).stdout.strip()
    )


def sign_in_to_github() -> None:
    """Before the first question, because a value that is shown only once must not get lost."""
    if not shutil.which("gh"):
        sys.exit(
            "The GitHub program is missing. Install it from https://cli.github.com, and open a new window."
        )
    status = ["gh", "auth", "status", "--hostname", "github.com"]
    while subprocess.run(status, capture_output=True, check=False).returncode:
        print("First sign in to GitHub: copy the code below, press Enter, and paste it in the browser.")
        login = ["gh", "auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"]
        # The Claude app uses the same sign-in, and it also changes workflows.
        if subprocess.run([*login, "--scopes", "workflow"], check=False).returncode:
            read("  That did not work. Press Enter to try again. ")


def copy(value: str) -> None:
    insist(lambda: subprocess.run(["clip"], input=value, text=True, check=True))


def save(**values: str) -> None:
    for name, value in values.items():
        github("secret", "set", name, value=value)
    print("  Saved at GitHub.")


def hand_over(value: str, question: str) -> None:
    copy(value)
    while read(question).lower() == "again":
        copy(value)


def set_up(account: str, *, everything: bool = False) -> None:
    sign_in_to_github()
    names = ("list", "--json", "name", "--jq", ".[].name")
    stored = set(github("secret", *names).split())
    is_running = "CLOUDFLARE_ACCOUNT_ID" in stored
    if is_running and not everything:
        sys.exit(
            'Everything is saved already. "new" behind the account ID makes new keys. Then the app stops until Render has'
            " them too and a release has run, everybody signs in again, and the older backups need the older password."
        )
    saved = set() if everything else stored
    # No keys, but GitHub hides only secrets in its logs, and anybody can read the logs of a public repository.
    addresses = {
        "LIVE_ADDRESS": (
            "Address of the app: https://niryatpath.<your name at Cloudflare>.workers.dev",
            r"workers\.dev",
        ),
        "STORAGE_ENDPOINT": ('Address of the storage: Neon, "Storage", "S3 endpoint"', r"neon\.tech"),
    }
    for name, (question, domain) in addresses.items():
        if name not in stored:
            check = matches(rf"https://[\w.-]+\.{domain}/?", "It does not look like that.")
            address = ask(question, check, is_secret=False).rstrip("/")
            github("secret", "set", name, value=address)
    print(
        "GitHub is ready. This asks for 7 values, and later for 4 from Render. If a page wants a card, stop there."
    )
    if "CLOUDFLARE_API_TOKEN" not in saved:
        page = "https://dash.cloudflare.com/profile/api-tokens"
        deploy = ask(
            f'1/7 Cloudflare token to release the app: {page} ("Create Token", template "Edit Cloudflare Workers",'
            " only this account)",
            check_deploy_token(account),
        )
        save(CLOUDFLARE_API_TOKEN=deploy)
    if "STORAGE_SECRET" not in saved:
        page = 'project "niryatpath", "Settings", "Credentials", "Create credential", only "storage"'
        key_id = ask(f"2/7 Key ID of the storage: Neon, {page}", matches(r"nak_\w+", "It starts with nak_."))
        secret = ask(
            "3/7 Secret of the same credential. Neon shows it only once.",
            matches(r"\S{16,}", "It is longer."),
        )
        save(STORAGE_KEY_ID=key_id, STORAGE_SECRET=secret)
    if "MAIL_PASSWORD" not in saved:
        sender = ask(
            "4/7 Gmail address that sends the sign-in codes. Take one that you use for nothing else.",
            matches(r"[^@\s]+@gmail\.com", "It must end with @gmail.com."),
            is_secret=False,
        )
        mail = ask(
            "5/7 App password of this address (16 letters): https://myaccount.google.com/apppasswords",
            check_mail(sender),
        )
        save(MAIL_USER=sender, MAIL_PASSWORD=mail.replace(" ", ""))

    # Render needs these two as well, and nobody can read them back from GitHub.
    models = ask(
        f"6/7 Cloudflare token for the models: https://dash.cloudflare.com/{account}/ai/workers-ai"
        ' ("Use REST API", "Create a Workers AI API Token"). Keep it until Render is done.',
        check_ai_token(account),
    )
    owner = ask(
        '7/7 Address of the database at Neon: project "niryatpath", "Connect", copy the address with its password',
        check_database,
    )
    owner = database_address(owner, pooled=False)
    signing, edge, backup, role = (secrets.token_urlsafe(36) for _ in range(4))
    insist(lambda: let_the_worker_in(owner, role))
    save(
        CLOUDFLARE_AI_TOKEN=models,
        DATABASE_URL_DIRECT=owner,
        DATABASE_URL_EDGE=database_address(owner, ROLE, role),
        JWT_SECRET=signing,
        EDGE_KEY=edge,
    )

    if is_running:
        print(
            '\nNow Render: https://dashboard.render.com. Replace these values under "Environment" of both services.'
        )
    else:
        print("\nNow Render: https://dashboard.render.com/blueprint/new")
        print(
            'Connect GitHub, only for "niryatpath", and choose the repository. Render then asks for 6 values.'
        )
    print('If you lose a copied value, type "again" and press Enter.')
    fields = {
        "ENGINE_EDGE_KEY": edge,
        "NIRYAT_EDGE_KEY": edge,
        "NIRYAT_DATABASE_URL": database_address(owner),
        "NIRYAT_JWT_SECRET": signing,
        "NIRYAT_CLOUDFLARE_AI_URL": f"{CLOUDFLARE}/{account}/ai/run",
        "NIRYAT_CLOUDFLARE_TOKEN": models,
    }
    try:
        for name, value in fields.items():
            hand_over(value, f"  {name} is copied. Paste it at Render, then press Enter here. ")
        hand_over(
            backup,
            "  The password of the backups is copied. Keep it in your password manager, then press Enter. ",
        )
    finally:
        copy(" ")
    render = matches(r"https://[\w-]+\.onrender\.com/?", "It looks like https://....onrender.com.")
    hook = matches(
        r"https://api\.render\.com/deploy/\S+\?key=\S+", "It starts with https://api.render.com/deploy/."
    )
    api = ask("1/4 Address of niryatpath-api at Render", render, is_secret=False).rstrip("/")
    engine = ask("2/4 Address of niryatpath-engine at Render", render, is_secret=False).rstrip("/")
    hooks = [
        ask(f'{number}/4 Deploy hook of {name}: its page at Render, "Settings", "Deploy Hook"', hook)
        for number, name in ((3, "niryatpath-engine"), (4, "niryatpath-api"))
    ]
    github("secret", "set", "RENDER_DEPLOY_HOOKS", value=" ".join(hooks))
    github("variable", "set", "API_URL", "--body", api)
    github("variable", "set", "ENGINE_URL", "--body", engine)
    # The last one, because it says that everything is there.
    github("secret", "set", "CLOUDFLARE_ACCOUNT_ID", value=account)
    print('\nEverything is in place. A release brings it online. Tell Claude: "go live".')
    print(
        "After the release, live-backup.cmd nightly starts the backups. It asks for the password of the backups."
    )


def after_the_release(account: str) -> None:
    owner = ask('1/4 Address of the database at Neon: project "niryatpath", "Connect"', check_database)
    owner = database_address(owner, pooled=False)
    name = ask("2/4 Your name", matches(r".{1,200}", "It is too long."), is_secret=False)
    email = ask(
        "3/4 Your email address", matches(r"[^@\s]+@[^@\s]+\.\w+", "Check it."), is_secret=False
    ).lower()
    with psycopg.connect(owner, connect_timeout=30) as connection:
        connection.execute(
            "INSERT INTO users (id, email, name, password_hash, locale, is_active, is_staff, created_at)"
            " VALUES (gen_random_uuid(), %s, %s, '!', 'en', true, true, now()) ON CONFLICT DO NOTHING",
            (email, name),
        )
    print("  You can sign in now.")
    token = ask("4/4 Cloudflare token for the models, the second one", check_ai_token(account))
    settings = {
        "NIRYAT_DATABASE_URL": owner,
        "NIRYAT_CLOUDFLARE_AI_URL": f"{CLOUDFLARE}/{account}/ai/run",
        "NIRYAT_CLOUDFLARE_TOKEN": token,
    }
    subprocess.run(
        [sys.executable, "-m", "niryat_api.cli", "load-official"], env=os.environ | settings, check=True
    )


def main() -> None:
    account, *rest = sys.argv[1:] or [""]
    if not re.fullmatch(r"[0-9a-f]{32}", account) or rest not in ([], ["after"], ["new"]):
        sys.exit("Use: live-setup.cmd <account ID of Cloudflare> [after | new]")
    try:
        after_the_release(account) if rest == ["after"] else set_up(account, everything=rest == ["new"])
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    main()

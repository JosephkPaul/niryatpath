"""Puts the passwords and keys of the live version where they belong, see docs/live.md. Start it with live-setup.cmd.

It asks for each value, hides what you paste, checks it at its provider, and sends it to the secrets of this repository. Nothing
is written to a file. "after" is for the time after the first release: your own account, and the texts for everybody.
"""

from __future__ import annotations

import os
import re
import secrets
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


def ask(question: str, check: Check, *, is_secret: bool = True) -> str:
    while True:
        value = (getpass if is_secret else input)(f"\n{question}\n> ").strip().strip("'\"")
        try:
            problem = check(value) if value else "Nothing arrived. Paste it with Ctrl+V or a right click."
        except (httpx.HTTPError, psycopg.Error, OSError, smtplib.SMTPException) as error:
            # Only the kind of the error, because its text can repeat the address with the password.
            problem = f"The provider did not accept it ({type(error).__name__})."
        if not problem:
            print("  Fine.")
            return value
        print(f"  {problem} Please try again, or stop with Ctrl+C.")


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
    done = subprocess.run(["gh", *arguments], input=value, capture_output=True, text=True, check=False)
    if done.returncode:
        sys.exit(f"GitHub refused: {done.stderr.strip()}")
    return done.stdout.strip()


def copy(value: str) -> None:
    subprocess.run(["clip"], input=value, text=True, check=True)


def set_up(account: str) -> None:
    print("This asks for 7 values, and later for 4 from Render. If a page wants a payment card, stop there.")
    print("Started again, it makes new keys, and then Render needs the new values too.")
    deploy = ask(
        "1/7 Cloudflare token to release the app: https://dash.cloudflare.com/profile/api-tokens"
        ' ("Create Token", template "Edit Cloudflare Workers", only this account)',
        check_deploy_token(account),
    )
    models = ask(
        f"2/7 Cloudflare token for the models: https://dash.cloudflare.com/{account}/ai/workers-ai"
        ' ("Use REST API", "Create a Workers AI API Token")',
        check_ai_token(account),
    )
    owner = ask(
        '3/7 Address of the database at Neon: project "niryatpath", "Connect", copy the address with its password',
        check_database,
    )
    owner = database_address(owner, pooled=False)
    credentials = 'Neon, project "niryatpath", "Settings", "Credentials", "Create credential", only "storage"'
    key_id = ask(f"4/7 Key ID of the storage: {credentials}", matches(r"nak_\w+", "It starts with nak_."))
    secret = ask(
        "5/7 Secret of the same credential. Neon shows it only once.", matches(r"\S{16,}", "It is longer.")
    )
    sender = ask(
        "6/7 Gmail address that sends the sign-in codes. Take one that you use for nothing else.",
        matches(r"[^@\s]+@gmail\.com", "It must end with @gmail.com."),
        is_secret=False,
    )
    mail = ask(
        "7/7 App password of this address (16 letters): https://myaccount.google.com/apppasswords",
        check_mail(sender),
    ).replace(" ", "")

    signing, edge, backup, role = (secrets.token_urlsafe(36) for _ in range(4))
    let_the_worker_in(owner, role)
    values = {
        "CLOUDFLARE_API_TOKEN": deploy,
        "CLOUDFLARE_AI_TOKEN": models,
        "DATABASE_URL_DIRECT": owner,
        "DATABASE_URL_EDGE": database_address(owner, ROLE, role),
        "STORAGE_KEY_ID": key_id,
        "STORAGE_SECRET": secret,
        "MAIL_USER": sender,
        "MAIL_PASSWORD": mail,
        "JWT_SECRET": signing,
        "EDGE_KEY": edge,
        "BACKUP_PASSWORD": backup,
    }
    for name, value in values.items():
        github("secret", "set", name, value=value)
    print(f"\nGitHub has {len(values)} secrets.")

    print("\nNow Render: https://dashboard.render.com/blueprint/new")
    print('Connect GitHub, only for "niryatpath", and choose the repository. Render then asks for 6 values.')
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
            copy(value)
            input(f"  {name} is copied. Paste it at Render, then press Enter here. ")
        copy(backup)
        input("  The password of the backups is copied. Keep it in your password manager, then press Enter. ")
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
    # The last one, because the release and the nightly backup do nothing without it.
    github("variable", "set", "CLOUDFLARE_ACCOUNT_ID", "--body", account)
    print('\nEverything is in place, and nothing is online yet. Tell Claude: "go live".')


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
    if not re.fullmatch(r"[0-9a-f]{32}", account) or rest not in ([], ["after"]):
        sys.exit("Use: live-setup.cmd <account ID of Cloudflare> [after]")
    try:
        after_the_release(account) if rest else set_up(account)
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    main()

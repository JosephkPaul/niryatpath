"""Copies the accounts and conversations of the live version to this computer, for the days when GitHub cannot do it.

GitHub makes this copy every night (infra/live/nightly-backup.yml), but not when its free minutes are used up. Start this
one with live-backup.cmd. With "nightly" it also gives the two values to the private repository that makes the nightly copy. It asks for the address of the database and the password of the backups. Both stay in the memory of
this program: no file, no window and no list of running programs shows them. The copy is encrypted before it is written, in the
same way as at GitHub, so docs/live.md brings both back with the same commands.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from live_setup import ask, check_database, database_address, github, read, sign_in_to_github

#: Beside all projects, so that it can never be uploaded with one of them.
FOLDER = Path(Path(__file__).resolve().anchor) / "NiryatPath backups"
#: A private repository: anybody can download the files that a workflow of a public one keeps.
NIGHTLY = "niryatpath-backup"
#: As long as GitHub keeps its copies.
KEPT = timedelta(days=14)
#: The same PostgreSQL as at Neon. The local version uses this image too, so it is often here already.
IMAGE = "pgvector/pgvector:pg17"
CIPHER = "openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -pass env:BACKUP_PASSWORD"
COPY = (
    'pg_dump "$DATABASE_URL" --format custom --no-owner --exclude-table-data "ref_*" --exclude-table-data "search_*"'
    f" --exclude-table-data file_passages --exclude-table-data sign_in_codes | {CIPHER} -salt"
)
#: A backup that nobody can read is none. This reads all of it, and counts the lines of the table with the accounts.
CHECK = f"{CIPHER} -d | pg_restore --file - | awk '/^COPY public.users /{{on=1; next}} /^\\\\\\.$/{{on=0}} on' | wc -l"


def in_container(
    command: str, keys: dict[str, str], source: Path | None = None, target: Path | None = None
) -> str:
    """Docker takes the values from the environment of this program, so its command has only their names."""
    names = [part for name in keys for part in ("-e", name)]
    nothing = Path(os.devnull)
    with (source or nothing).open("rb") as given, (target or nothing).open("wb") as written:
        done = subprocess.run(
            ["docker", "run", "--rm", "-i", *names, IMAGE, "bash", "-o", "pipefail", "-c", command],
            stdin=given,
            stdout=written if target else subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, **keys},
            check=False,
        )
    if done.returncode:
        said = done.stderr.decode(errors="replace").strip()
        for value in keys.values():
            said = said.replace(value, "…")
        raise RuntimeError(said or f"status {done.returncode}")
    return (done.stdout or b"").decode().strip()


def is_docker_ready() -> bool:
    return subprocess.run(["docker", "info"], capture_output=True, check=False).returncode == 0


def start_docker() -> None:
    if is_docker_ready():
        return
    print("Docker starts. This takes up to three minutes.")
    leftovers = Path(os.environ["LOCALAPPDATA"]) / "Docker" / "run"
    program = Path(os.environ["PROGRAMFILES"]) / "Docker" / "Docker" / "Docker Desktop.exe"
    running = subprocess.run(["tasklist"], capture_output=True, text=True, check=False).stdout
    # Docker Desktop cannot remove the connections of its last run, and then it does not start. A new folder helps.
    if "com.docker.backend" not in running and leftovers.exists():
        leftovers.rename(leftovers.with_name(f"run-old-{datetime.now():%Y%m%d-%H%M%S}"))
    subprocess.Popen([program, "--minimized"])
    until = time.monotonic() + 180
    while not is_docker_ready():
        if time.monotonic() > until:
            sys.exit(
                "Docker did not start. Open Docker Desktop, wait until it is green, and start this again."
            )
        time.sleep(3)


def password(question: str) -> str:
    """Asks twice, because a copy with a mistyped password can never be opened again."""
    while True:
        first = ask(
            question, lambda value: None if len(value) >= 12 else "The password of the backups is longer."
        )
        if read("Once more, to be sure\n> ", is_secret=True).strip("'\"") == first:
            return first
        print("  The two are different.")


def forget_old(folder: Path, now: datetime) -> None:
    for old in folder.glob("niryatpath-*.backup"):
        if now - datetime.fromtimestamp(old.stat().st_mtime) > KEPT:
            old.unlink()


def back_up(address: str, secret: str, folder: Path) -> tuple[Path, int]:
    """Returns the encrypted copy and the number of accounts in it."""
    now = datetime.now()
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / f"niryatpath-{now:%Y-%m-%d-%H%M}.backup"
    unfinished = copy.with_suffix(".unfinished")  # half a copy must not look like a whole one
    try:
        in_container(COPY, {"DATABASE_URL": address, "BACKUP_PASSWORD": secret}, target=unfinished)
        accounts = int(in_container(CHECK, {"BACKUP_PASSWORD": secret}, source=unfinished))
        if accounts == 0:
            raise RuntimeError("There is no account in the copy.")
        unfinished.replace(copy)
    finally:
        unfinished.unlink(missing_ok=True)
    forget_old(folder, now)
    return copy, accounts


def make_it_nightly(address: str, secret: str) -> None:
    repository = f"{github('api', 'user', '--jq', '.login')}/{NIGHTLY}"
    if github("repo", "view", repository, "--json", "isPrivate", "--jq", ".isPrivate") != "true":
        sys.exit(f"{repository} is not private, so the nightly copy got no keys.")
    for name, value in {"DATABASE_URL_DIRECT": address, "BACKUP_PASSWORD": secret}.items():
        github("secret", "set", name, "--repo", repository, value=value)
    print(f"{repository} has both values and makes a copy every night.")


def main() -> None:
    is_nightly = sys.argv[1:] == ["nightly"]
    if is_nightly:
        sign_in_to_github()
    start_docker()
    owner = ask(
        '1/2 Address of the database: https://console.neon.tech, project "niryatpath", "Connect", copy the address with its'
        " password",
        check_database,
    )
    secret = password('2/2 Password of the backups, from your password manager ("BACKUP_PASSWORD")')
    owner = database_address(owner, pooled=False)
    print("\nThe copy is made. This can take a minute.")
    try:
        copy, accounts = back_up(owner, secret, FOLDER)
    except RuntimeError as error:
        sys.exit(f"This did not work, and nothing was saved: {error}")
    print(
        f"Done: {copy} ({copy.stat().st_size / 1024:,.0f} KB, encrypted). It can be read, and has {accounts} accounts."
    )
    if is_nightly:
        make_it_nightly(owner, secret)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")

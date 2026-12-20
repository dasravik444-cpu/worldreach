"""robots intl: the two clinic robots become Aurenflow International 2 and 3 (owner, 19 Dec 2026).

    robots intl          shows the plan and changes nothing
    robots intl go       does it (only after the owner's yes)

What "go" does, in this order (every step can be run again; a finished step is skipped):
  1. ~/robots/worldreach-2 and ~/robots/worldreach-3: WorldReach's code (a copy of the same branch as wr).
  2. Their settings.txt: the clinic robot's sender details and mailboxes (cgw -> wr2, cg -> wr3; owner, 20 Dec 2026: to match his session names), WorldReach's Google
     Sheet and Google key, ROBOT_ID, MARKETS and TERRITORY. Clinic-only settings stay behind (their names are shown).
  3. Their memory: each mailbox's warm-up state and sending history from the clinic robot (so no limit, ramp or brake
     changes: the owner's rule), but NOT the clinic conversations; WorldReach's lead databases of the cities they
     take over (wr2: UK and Ireland, wr3: Austin, Nashville ...), and the overview PDF with the owner's phone.
  4. WorldReach gets TERRITORY=us-east: its first e-mails and lead search stay in the US Eastern time zone; its open
     conversations everywhere finish from WorldReach as before.
  5. cg and cgw are switched off and retired (robots on leaves them off); their folders and memory stay as they are.
  6. The services robot-wr2 / robot-wr3 and the commands wr2 / wr3; then  wr2 check  and  wr3 check  (send nothing).
Switching wr2 and wr3 on, and restarting wr, is the last step:  robots on .
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROBOTS_DIR = Path(os.environ.get("ROBOTS_DIR") or Path.home() / "robots")
CONF_DIR = Path(os.environ.get("ROBOTS_CONF_DIR") or Path.home() / ".config" / "robots")
GITHUB = os.environ.get("ROBOTS_GIT_BASE") or "https://github.com/dasravik444-cpu"


@dataclass(frozen=True)
class New:
    id: str                 # wr2
    folder: str             # worldreach-2
    from_id: str            # cg: the clinic robot whose mailboxes it takes
    from_folder: str
    markets: str
    territory: str          # a name in config/territories.toml
    label: str


NEW = [
    New("wr2", "worldreach-2", "cgw", "clinicgrowth-intl", "gb,ie", "uk-ireland", "Aurenflow International 2 (UK, Ireland)"),
    New("wr3", "worldreach-3", "cg", "clinicgrowth", "us", "us-west", "Aurenflow International 3 (rest of the US)"),
]
WR_TERRITORY = "us-east"
# Settings a new robot takes from the clinic robot whose mailboxes it gets (the rest are clinic-only).
FROM_CLINIC = ("SENDER_NAME", "SENDER_BUSINESS", "SENDER_PHONE", "SENDER_WEBSITE", "POSTAL_ADDRESS", "NOTIFY_EMAIL",
               "BOOKING_LINK", "LIVE", "ROBOT_EMAILS", "ROBOT_LEADS", "ROBOT_AUTO_UPDATE", "ROBOT_TZ", "SENDING_PLAN",
               "OUTLOOK_CLIENT_ID", "OUTLOOK_TENANT", "HEARTBEAT_URL")
FROM_CLINIC_PREFIX = ("MAILBOX_",)
RENAMED = {"HEALTHCHECK_URL": "HEARTBEAT_URL"}           # the clinic robot's name for the same watchdog
# Settings a new robot takes from WorldReach (the Sheet all three share).
FROM_WR = ("WR_SHEET_ID", "BRAVE_API_KEY")


def read_settings(path: Path) -> list[tuple[str, str]]:
    out = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, _, v = s.partition("=")
            out.append((k.strip().upper(), v.strip()))
    return out


def new_settings(n: New, clinic: list[tuple[str, str]], wr: list[tuple[str, str]]) -> tuple[str, list[str]]:
    """(settings.txt for the new robot, names of the clinic settings left behind)."""
    keep, left = {}, []
    for k, v in clinic:
        k2 = RENAMED.get(k, k)
        if k2 in FROM_CLINIC or k2.startswith(FROM_CLINIC_PREFIX):
            keep.setdefault(k2, v)
        elif k not in FROM_WR:
            left.append(k)
    wr_d = dict(wr)
    lines = [f"# {n.label} - made by  robots intl go  from {n.from_id}'s settings (its mailboxes) and WorldReach's",
             "# Google Sheet. Change with  " + n.id + " settings .", ""]
    for k in FROM_WR:
        if wr_d.get(k):
            lines.append(f"{k}={wr_d[k]}")
    lines += [f"ROBOT_ID={n.id}", f"MARKETS={n.markets}", f"TERRITORY={n.territory}", ""]
    lines += [f"{k}={v}" for k, v in keep.items()]
    return "\n".join(lines) + "\n", sorted(set(left))


def set_setting(path: Path, key: str, value: str) -> bool:
    """KEY=value in a settings file (replaced or added). True when the file changed."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    want = f"{key}={value}"
    out, found = [], False
    for line in lines:
        if line.strip().upper().startswith(key + "="):
            found = True
            out.append(want)
        else:
            out.append(line)
    if not found:
        out.append(want)
    if out == lines:
        return False
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return True


def copy_db(src: Path, dest: Path) -> None:
    """A consistent copy of a SQLite file that another robot may be writing (the backup API)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".copying")
    tmp.unlink(missing_ok=True)
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=60)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    os.replace(tmp, dest)


def territory_cities(wr_dir: Path, name: str) -> list[str]:
    sys.path.insert(0, str(wr_dir))
    try:
        from worldreach import instance as I
    finally:
        sys.path.pop(0)
    return I.load_territories(wr_dir)[name]


def lead_dbs(wr_data: Path, terr: list[str]) -> list[Path]:
    """WorldReach's lead databases (data/<market>-<city>.sqlite) of the cities in a territory."""
    out = []
    for p in sorted(wr_data.glob("*-*.sqlite")):
        code, _, city = p.stem.partition("-")
        if len(code) == 2 and (code in terr or f"{code}/{city}" in terr):
            out.append(p)
    return out


def carry_mailboxes(clinic_db: Path, dest_db: Path, addresses: list[str], store_cls) -> dict[str, int]:
    """Each mailbox's warm-up state (meta box:<address>), its sending history and its events, from the clinic robot's
    memory into the new robot's - not the clinic conversations themselves. Returns sends copied per address."""
    src = sqlite3.connect(f"file:{clinic_db}?mode=ro", uri=True, timeout=60)
    dst = store_cls(str(dest_db))
    copied: dict[str, int] = {}
    try:
        with dst.tx():
            for addr in (a.lower() for a in addresses):
                row = src.execute("SELECT value FROM meta WHERE key=?", (f"box:{addr}",)).fetchone()
                if row and dst.one("SELECT 1 FROM meta WHERE key=?", (f"box:{addr}",)) is None:
                    dst.conn.execute("INSERT INTO meta(key, value) VALUES(?,?)", (f"box:{addr}", row[0]))
                if dst.scalar("SELECT COUNT(*) FROM sends WHERE mailbox=?", (addr,), 0):
                    copied[addr] = 0          # done before (a second run)
                    continue
                rows = src.execute("SELECT email, lead_key, mailbox, step, msgid, sent_at, day, status, error FROM sends "
                                   "WHERE mailbox=?", (addr,)).fetchall()
                dst.conn.executemany("INSERT INTO sends(email, lead_key, mailbox, step, msgid, sent_at, day, status, "
                                     "error) VALUES(?,?,?,?,?,?,?,?,?)", rows)
                ev = src.execute("SELECT at, mailbox, kind, detail FROM events WHERE mailbox=?", (addr,)).fetchall()
                dst.conn.executemany("INSERT INTO events(at, mailbox, kind, detail) VALUES(?,?,?,?)", ev)
                copied[addr] = len(rows)
    finally:
        dst.close()
        src.close()
    return copied


def google_key(secrets: Path) -> Path | None:
    for p in sorted(secrets.glob("*.json")):
        try:
            if json.loads(p.read_text(encoding="utf-8-sig")).get("type") == "service_account":
                return p
        except (OSError, ValueError, AttributeError):
            continue
    return None


def git(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True)


# ---------------------------------------------------------------------------------------------------- plan / go
def plan(root: Path = ROBOTS_DIR) -> tuple[list[str], list[str]]:
    """(what would be done, problems that stop it)."""
    wr = root / "worldreach"
    steps, problems = [], []
    if not (wr / "settings.txt").is_file():
        problems.append("WorldReach (~/robots/worldreach) has no settings.txt")
    if not (wr / "config" / "territories.toml").is_file():
        problems.append("WorldReach's code has no config/territories.toml: it is not the new version yet (wr update)")
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=wr).stdout.strip() or "?"
    for n in NEW:
        clinic = root / n.from_folder
        if not (clinic / "settings.txt").is_file():
            problems.append(f"{n.from_id} ({clinic}) has no settings.txt")
            continue
        cset = read_settings(clinic / "settings.txt")
        boxes = sorted({v for k, v in cset if k.startswith("MAILBOX_") and k.endswith("_ADDRESS")})
        try:
            terr = territory_cities(wr, n.territory)
        except (KeyError, ImportError, OSError) as exc:
            problems.append(f"territory {n.territory}: {exc}")
            terr = []
        dbs = lead_dbs(wr / "data", terr)
        _, left = new_settings(n, cset, read_settings(wr / "settings.txt"))
        steps.append(f"{n.id} = {n.label}: folder ~/robots/{n.folder} (WorldReach's code, branch {branch})")
        steps.append(f"  mailboxes from {n.from_id}: {len(boxes)} (warm-up state and sending history carried; "
                     f"the clinic conversations are not)")
        steps.append(f"  territory {n.territory}: {', '.join(terr)}")
        steps.append(f"  lead databases from WorldReach: {', '.join(p.stem for p in dbs) or 'none yet'}")
        if left:
            steps.append(f"  clinic-only settings left behind: {', '.join(left)}")
    steps.append(f"wr: TERRITORY={WR_TERRITORY} (first e-mails and lead search in the US Eastern time zone; its open "
                 "conversations everywhere finish as before)")
    steps.append("cg, cgw: switched off and retired (folders and memory kept)")
    steps.append("services robot-wr2, robot-wr3 and commands wr2, wr3; then  wr2 check ,  wr3 check  (send nothing)")
    return steps, problems


def go(root: Path = ROBOTS_DIR, conf: Path = CONF_DIR, *, source: str = "", run=subprocess.run) -> int:
    steps, problems = plan(root)
    if problems:
        print("Stopped before changing anything:\n  - " + "\n  - ".join(problems))
        return 1
    wr = root / "worldreach"
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=wr).stdout.strip()
    origin = git("remote", "get-url", "origin", cwd=wr).stdout.strip() or f"{GITHUB}/worldreach"
    sys.path.insert(0, str(wr))
    from worldreach.outreach.store import Store

    wr_settings = read_settings(wr / "settings.txt")
    for n in NEW:
        dest = root / n.folder
        print(f"\n== {n.id}: {n.label}")
        # 1. the code
        if not (dest / ".git").is_dir():
            r = git("clone", "-q", "-b", branch, source or str(wr), str(dest))
            if r.returncode:
                print(f"  could not copy the code: {r.stderr.strip()}")
                return 1
            git("remote", "set-url", "origin", origin, cwd=dest)
            git("fetch", "-q", "origin", cwd=dest)
            git("branch", "-q", f"--set-upstream-to=origin/{branch}", branch, cwd=dest)
            print(f"  code: {git('rev-parse', '--short', 'HEAD', cwd=dest).stdout.strip()} (branch {branch})")
        else:
            print("  code: already there")
        # (its Python packages: scripts/run.sh installs them on the first  wr2 check , a few minutes)
        # 2. settings
        clinic = root / n.from_folder
        cset = read_settings(clinic / "settings.txt")
        if not (dest / "settings.txt").is_file():
            text, left = new_settings(n, cset, wr_settings)
            (dest / "settings.txt").write_text(text, encoding="utf-8")
            os.chmod(dest / "settings.txt", 0o600)
            print("  settings.txt written" + (f" (left behind: {', '.join(left)})" if left else ""))
        else:
            print("  settings.txt: already there, kept")
        key = google_key(wr / "secrets")
        if key and not google_key(dest / "secrets"):
            (dest / "secrets").mkdir(exist_ok=True)
            shutil.copy2(key, dest / "secrets" / key.name)
            os.chmod(dest / "secrets" / key.name, 0o600)
            print("  Google key: WorldReach's (the shared Sheet)")
        # 3. memory
        data = dest / "data"
        data.mkdir(exist_ok=True)
        boxes = sorted({v for k, v in cset if k.startswith("MAILBOX_") and k.endswith("_ADDRESS")})
        if (clinic / "data" / "outreach.sqlite").is_file():
            copied = carry_mailboxes(clinic / "data" / "outreach.sqlite", data / "outreach.sqlite", boxes, Store)
            print(f"  mailboxes' warm-up and history: {sum(copied.values())} sends carried for {len(copied)} mailbox(es)")
        for db in lead_dbs(wr / "data", territory_cities(wr, n.territory)):
            if not (data / db.name).exists():
                copy_db(db, data / db.name)
                print(f"  lead database {db.stem}: copied")
        pdf = wr / "data" / "brochure.pdf"
        if pdf.is_file() and not (data / "brochure.pdf").exists():
            shutil.copy2(pdf, data / "brochure.pdf")
            print("  overview PDF: WorldReach's own copy (with your phone)")
    # 4. WorldReach's territory
    if set_setting(wr / "settings.txt", "TERRITORY", WR_TERRITORY):
        print(f"\n== wr: TERRITORY={WR_TERRITORY}")
    # 5. retire the clinic robots
    conf.mkdir(parents=True, exist_ok=True)
    for old in ("cg", "cgw"):
        run(["bash", str(wr / "laptop" / "robots.sh"), old, "off"], check=False)
        (conf / f"retired-{old}").write_text("replaced by Aurenflow International 2/3 (robots intl go)\n")
    print("\n== cg, cgw: off and retired")
    # 6. services and commands
    run(["bash", str(wr / "laptop" / "install.sh"), "--services-only"], check=False)
    print("\nDone. Next:  wr2 check   wr3 check   then   robots on")
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(line_buffering=True)            # in order with the robots' own lines
    ap = argparse.ArgumentParser(prog="robots intl", description=__doc__.split("\n\n")[0])
    ap.add_argument("what", nargs="?", default="plan", choices=("plan", "go"))
    a = ap.parse_args(argv)
    if a.what == "plan":
        steps, problems = plan()
        print("What  robots intl go  would do (nothing has been changed):\n")
        print("\n".join(steps))
        if problems:
            print("\nIt cannot start yet:\n  - " + "\n  - ".join(problems))
        return 0
    return go()


if __name__ == "__main__":
    sys.exit(main())

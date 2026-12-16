"""robots import: bring the robots' memory, settings and keys over from the tablet (laptop/tablet/export.sh made them).

    robots import                 the newest robots-move-... folder in the Downloads folder
    robots import FOLDER          that folder
    robots import --keep          ... and keep the folder afterwards (it holds your Gmail app passwords)
    robots import --only wr,cg    only these robots

The folder holds one packed file per robot (wr.tar.gz, ar.tar.gz, cg.tar.gz, cgw.tar.gz, pp-data.tar.gz,
pp-code.tar.gz) and manifest.txt with their checksums. For each robot only the files that are the robot's OWN - the
ones git never tracks: settings.txt, secrets/, data/ (the memory: which business got which e-mail, follow-ups, the Do
Not Contact list, the warm-up), clients-data/, your PDFs - are copied into its folder under ~/robots. The code itself
stays the laptop's. A file the laptop already had is kept in ~/.robots-import-backup first. The robot must be off.
Standard Python only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

HOME = Path.home()
ROBOTS_DIR = Path(os.environ.get("ROBOTS_DIR") or HOME / "robots")
PP_HOME = Path(os.environ.get("PP_HOME") or HOME / ".plant-parlour")
SYSTEMCTL = os.environ.get("ROBOTS_SYSTEMCTL") or "systemctl"
FOLDERS = {"wr": "worldreach", "ar": "review-leads", "cg": "clinicgrowth", "cgw": "clinicgrowth-intl",
           "pp": "plant-parlour-v2"}
ORDER = ["wr", "ar", "cg", "cgw", "pp"]
# Never brought over: the tablet's own Python, caches, locks and stop marks (the laptop's robot must be able to start).
SKIP = re.compile(r"(^|/)(\.git|\.venv|venv|__pycache__|\.pytest_cache|\.ruff_cache|update)(/|$)|\.pyc$|"
                  r"(^|/)(robot\.stop|moved-out\.txt|[^/]*\.lock|[^/]*\.pid|service\.stop|stopped)$|"
                  r"^data/backups(/|$)|^backups(/|$)")


def say(msg: str) -> None:
    print(msg, flush=True)


def download_dirs() -> list[Path]:
    out = []
    for p in (os.environ.get("DOWNLOAD_DIR", ""), str(HOME / "Downloads")):
        if p and Path(p).is_dir() and Path(p) not in out:
            out.append(Path(p))
    return out


def find_bundle(arg: str | None) -> Path:
    if arg:
        p = Path(arg).expanduser()
        if p.is_file() and p.name == "manifest.txt":
            p = p.parent
        if not (p / "manifest.txt").is_file():
            sys.exit(f"{p} is not a robots-move folder (it has no manifest.txt).")
        return p
    found = [d for base in download_dirs() for d in base.glob("robots-move-*") if (d / "manifest.txt").is_file()]
    if not found:
        where = ", ".join(str(d) for d in download_dirs()) or "~/Downloads"
        sys.exit("No robots-move-... folder in your Downloads folder (" + where + ").\n"
                 "On the tablet, run the export first (laptop/README.md, step 4), then copy its folder here.")
    return max(found, key=lambda d: d.stat().st_mtime)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_manifest(bundle: Path) -> dict[str, str]:
    """{file name: checksum}; stops when a file is missing or damaged (a copy that broke off halfway)."""
    want = {}
    for line in (bundle / "manifest.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            want[parts[-1].lstrip("*")] = parts[0]
    bad = [n for n, s in want.items() if not (bundle / n).is_file() or sha256(bundle / n) != s]
    if bad:
        sys.exit("These files are missing or damaged (copy the folder from the tablet again): " + ", ".join(bad))
    return want


def service_active(rid: str) -> bool:
    try:
        r = subprocess.run([SYSTEMCTL, "--user", "is-active", f"robot-{rid}.service"], capture_output=True, text=True,
                           timeout=20)
        return r.stdout.strip() in ("active", "activating", "deactivating", "reloading")
    except (OSError, subprocess.TimeoutExpired):
        return False


def safe_extract(archive: Path, dest: Path) -> list[str]:
    """Unpack into dest (a new temporary folder); only plain files and folders, never outside dest. The relative
    paths of the files."""
    names = []
    with tarfile.open(archive, "r:gz") as tar:
        for m in tar.getmembers():
            name = m.name[2:] if m.name.startswith("./") else m.name
            if not name or name == ".":
                continue
            if name.startswith("/") or ".." in Path(name).parts or not (m.isfile() or m.isdir()):
                continue                                   # links, devices, absolute or escaping paths: never
            target = dest / name
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(m)
            if src is None:
                continue
            with src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            os.utime(target, (m.mtime, m.mtime))
            names.append(name)
    return names


def git_ignored(repo: Path, names: list[str]) -> set[str]:
    """Which of these paths git never tracks in this robot's folder: the robot's own files."""
    if not names:
        return set()
    r = subprocess.run(["git", "-C", str(repo), "check-ignore", "--no-index", "--stdin"], input="\n".join(names) + "\n",
                       capture_output=True, text=True)
    return {line.strip() for line in r.stdout.splitlines() if line.strip()}


def place(src_root: Path, names: list[str], dest: Path, backup: Path) -> int:
    n = 0
    for name in names:
        target = dest / name
        if target.exists() and target.is_file():
            keep = backup / name
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, keep)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_root / name, target)
        if name in ("settings.txt", ".env", "settings.env") or name.startswith("secrets/") or name.endswith(".json") \
                and "service" in name:
            os.chmod(target, 0o600)
        n += 1
    return n


def fix_pp_settings(path: Path) -> None:
    """The tablet wrote its own paths (/root/.plant-parlour/...) into settings.env: here they are under PP_HOME."""
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^(GOOGLE_SERVICE_ACCOUNT_FILE=)/[^\n]*/\.plant-parlour/", r"\g<1>" + str(PP_HOME) + "/", text)
    if new != text:
        path.write_text(new, encoding="utf-8")
    os.chmod(path, 0o600)


def summary(rid: str, dest: Path) -> str:
    if rid == "pp":
        dbs = list((PP_HOME / "state").glob("*.sqlite"))
    else:
        dbs = list((dest / "data").glob("*.sqlite"))
    size = sum(p.stat().st_size for p in dbs) / 1e6
    return f"{len(dbs)} memory file(s), {size:.1f} MB"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="robots import", description=__doc__.split("\n")[0])
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--keep", action="store_true", help="keep the robots-move folder afterwards")
    ap.add_argument("--only", default="", help="only these robots, e.g. wr,cg")
    ap.add_argument("--tablet", action="store_true", help="run by laptop/tablet/import.sh on the tablet (it keeps the "
                    "folder and says what comes next itself)")
    a = ap.parse_args(argv)
    bundle = find_bundle(a.folder)
    say(f"Importing from {bundle}")
    files = check_manifest(bundle)
    only = [x.strip() for x in a.only.split(",") if x.strip()] or ORDER
    todo = [r for r in ORDER if r in only and (f"{r}.tar.gz" in files or (r == "pp" and "pp-data.tar.gz" in files))]
    if not todo:
        sys.exit("The folder holds none of the robots asked for.")
    running = [r for r in todo if service_active(r)]
    if running:
        sys.exit("Switch these robots off on the laptop first (their memory is about to be replaced): "
                 + "  ".join(f"{r} off" for r in running))
    backup = HOME / ".robots-import-backup" / time.strftime("%Y%m%d-%H%M%S")
    done = []
    for rid in todo:
        dest = ROBOTS_DIR / FOLDERS[rid]
        if not (dest / ".git").is_dir():
            say(f"  {rid}: not installed here ({dest}) - skipped"
                + ("" if a.tablet else " (bash ~/robots/worldreach/laptop/install.sh)"))
            continue
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            if rid == "pp":
                names = [n for n in safe_extract(bundle / "pp-data.tar.gz", tmp / "data") if not SKIP.search(n)]
                PP_HOME.mkdir(parents=True, exist_ok=True)
                os.chmod(PP_HOME, 0o700)
                n = place(tmp / "data", names, PP_HOME, backup / "plant-parlour-data")
                fix_pp_settings(PP_HOME / "settings.env")
                if "pp-code.tar.gz" in files:
                    code = [x for x in safe_extract(bundle / "pp-code.tar.gz", tmp / "code") if not SKIP.search(x)]
                    n += place(tmp / "code", sorted(git_ignored(dest, code)), dest, backup / "plant-parlour-v2")
            else:
                names = [x for x in safe_extract(bundle / f"{rid}.tar.gz", tmp) if not SKIP.search(x)]
                own = sorted(git_ignored(dest, names))
                n = place(tmp, own, dest, backup / FOLDERS[rid])
            done.append(rid)
            say(f"  {rid}: {n} files ({summary(rid, dest)})")
    # A clean start: the laptop's robots must not think they were stopped from outside a moment ago.
    for rid in done:
        if rid == "pp":
            continue
        st = ROBOTS_DIR / FOLDERS[rid] / "data" / "robot-status.json"
        try:
            d = json.loads(st.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "heartbeat" in d:
            d["heartbeat"] = 0
        if isinstance(d.get("scheduler"), dict):
            d["scheduler"]["heartbeat"] = 0
        st.write_text(json.dumps(d, indent=1), encoding="utf-8")
    if a.tablet:
        return 0 if done else 1
    say("")
    if backup.exists():
        say(f"Files the laptop had before are kept in {backup}")
    if not a.keep and set(done) >= {r for r in todo}:
        shutil.rmtree(bundle, ignore_errors=True)
        say(f"Deleted {bundle.name} from Downloads: it held your Gmail app passwords. "
            "Delete the same folder on the tablet too.")
    say("Next:  robots doctor   then   " + "   ".join(f"{r} check" for r in done) + "   then   robots on")
    return 0


if __name__ == "__main__":
    sys.exit(main())

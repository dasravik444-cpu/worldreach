"""The laptop kit (laptop/): install.sh, the robots/wr/ar/cg/cgw/pp commands, the tablet's export and the laptop's
import - run for real in a sandbox: a pretend HOME, pretend GitHub repositories (tiny git repos with the robots'
layout), a pretend systemd and a pretend proot-distro. Nothing is installed and nothing leaves the machine."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parent.parent / "laptop"
REPOS = {"worldreach": "runsh", "review-leads": "ar", "clinic-growth": "runsh", "plant-parlour-v2": "pp"}

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash scripts")


def sh(args, env, cwd=None, input_=None, check=True):
    r = subprocess.run(args, env=env, cwd=cwd, input=input_, capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        raise AssertionError(f"{args} -> {r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
    return r


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@x"})


def fake_github(root: Path) -> Path:
    """Four tiny repositories with a 'laptop' branch, the files the kit relies on, and the robots' .gitignore."""
    base = root / "github"
    for name, kind in REPOS.items():
        work = root / "src" / name
        (work / "scripts").mkdir(parents=True)
        (work / "android").mkdir()
        (work / "requirements.txt").write_text("requests\n")
        (work / ".gitignore").write_text("data/\nsettings.txt\nsecrets/*\n!secrets/README.txt\n.venv/\nmarketing/own/\n")
        (work / "scripts" / "run.sh").write_text('#!/usr/bin/env bash\necho "run.sh $*"\n')
        (work / "android" / "inside.sh").write_text('#!/usr/bin/env bash\necho "inside $*"\n')
        (work / "code.py").write_text("print('the laptop code')\n")
        if name == "worldreach":                      # the kit itself lives here
            subprocess.run(["cp", "-r", str(KIT), str(work / "laptop")], check=True)
        git("init", "-q", "-b", "main", cwd=work)
        git("add", "-A", cwd=work)
        git("commit", "-q", "-m", "start", cwd=work)
        git("branch", "laptop", cwd=work)
        git("clone", "-q", "--bare", str(work), str(base / name), cwd=root)
    return base


def fake_bin(root: Path) -> Path:
    """systemctl that remembers what was switched on; loginctl; proot-distro over a pretend Ubuntu folder."""
    b = root / "bin"
    b.mkdir()
    (b / "systemctl").write_text(r'''#!/usr/bin/env bash
echo "$*" >> "$SANDBOX/systemctl.log"
[ "$1" = --user ] && shift
state="$SANDBOX/units"; mkdir -p "$state"
case "$1" in
  is-active)  [ -f "$state/$2.active" ] && echo active || { echo inactive; exit 3; } ;;
  is-enabled) [ -f "$state/$2.enabled" ] && echo enabled || { echo disabled; exit 1; } ;;
  enable)     [ "$2" = --now ] && { touch "$state/$3.enabled" "$state/$3.active"; } ;;
  disable)    [ "$2" = --now ] && rm -f "$state/$3.enabled" "$state/$3.active" ;;
  *) ;;
esac
exit 0
''')
    (b / "journalctl").write_text("#!/usr/bin/env bash\nexit 0\n")
    (b / "proot-distro").write_text(r'''#!/usr/bin/env bash
# proot-distro login NAME -- CMD...: /root is $SANDBOX/rootfs/NAME/root
[ "$1" = login ] || exit 1
name="$2"; shift 2
root="$SANDBOX/rootfs/$name/root"
while [ "$1" != -- ]; do [ "$1" = --shared-home ] && root="$HOME"; shift; done
shift
args=()
for a in "$@"; do args+=("${a//\/root/$root}"); done
exec "${args[@]}"
''')
    for cmd in ("wr", "ar", "cg", "cgw", "pp", "robot"):   # the tablet's own commands: "off" marks a clean stop
        (b / cmd).write_text(f'#!/usr/bin/env bash\necho "{cmd} $*" >> "$SANDBOX/tablet.log"\n')
    for f in b.iterdir():
        f.chmod(0o755)
    return b


@pytest.fixture()
def sandbox(tmp_path):
    github = fake_github(tmp_path)
    b = fake_bin(tmp_path)
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    env = {"PATH": f"{b}:{home}/.local/bin:/usr/bin:/bin", "HOME": str(home), "SANDBOX": str(tmp_path),
           "ROBOTS_GIT_BASE": str(github), "ROBOTS_SKIP_SYSTEM": "1", "ROBOTS_SKIP_PIP": "1", "USER": "ravik",
           "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1"}
    return tmp_path, home, env


def install(sandbox):
    root, home, env = sandbox
    return sh(["bash", str(KIT / "install.sh")], env)


def test_install_puts_five_robots_in_their_own_folders_with_a_service_each_and_switches_none_on(sandbox):
    root, home, env = sandbox
    out = install(sandbox).stdout
    for folder in ("worldreach", "review-leads", "clinicgrowth", "clinicgrowth-intl", "plant-parlour-v2"):
        d = home / "robots" / folder
        assert (d / ".git").is_dir()
        assert subprocess.run(["git", "-C", str(d), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True,
                              text=True).stdout.strip() == "laptop"
    units = home / ".config/systemd/user"
    wr = (units / "robot-wr.service").read_text()
    assert f"ExecStart=/bin/bash {home}/robots/worldreach/scripts/run.sh robot serve" in wr
    assert f"ExecStop=/bin/bash {home}/robots/worldreach/laptop/robot-stop.sh {home}/robots/worldreach/data/robot.stop $MAINPID" in wr
    assert "Restart=always" in wr and "ROBOT_HOST=laptop" in wr
    cgw = (units / "robot-cgw.service").read_text()
    assert f"WorkingDirectory={home}/robots/clinicgrowth-intl" in cgw    # the folder's name makes it the world robot
    pp = (units / "robot-pp.service").read_text()
    assert f"ExecStart={home}/.plant-parlour/venv/bin/python -m leadgen tablet serve" in pp
    assert "PP_UPDATE_BRANCH=laptop" in pp and "KillMode=mixed" in pp
    envf = (home / ".config/robots/env").read_text()
    assert "ROBOT_HOST=laptop" in envf and f"DOWNLOAD_DIR={home}/Downloads" in envf and "LOCAL_AI_URL=\n" in envf
    assert "PP_UPDATE_BRANCH=laptop" in envf                                   # pp update by hand follows it too
    for c in ("robots", "wr", "ar", "cg", "cgw", "pp"):
        assert os.path.realpath(home / ".local/bin" / c) == str(home / "robots/worldreach/laptop/robots.sh")
    assert not list((root / "units").glob("*.enabled")) if (root / "units").exists() else True
    assert "Nothing is switched on and nothing was sent" in out


def test_install_again_keeps_the_laptops_settings_and_follows_a_new_branch(sandbox):
    root, home, env = sandbox
    install(sandbox)
    envf = home / ".config/robots/env"
    envf.write_text(envf.read_text() + "MY_OWN=1\n")
    for name in REPOS:                                   # the laptop work merged: main is the branch to follow now
        subprocess.run(["git", "--git-dir", str(root / "github" / name), "branch", "-f", "main", "laptop"], check=True)
    out = sh(["bash", str(KIT / "install.sh")], {**env, "ROBOTS_BRANCH": "main"}).stdout
    assert "MY_OWN=1" in envf.read_text() and "PP_UPDATE_BRANCH=main" in envf.read_text()
    assert "worldreach: " in out and "(branch main)" in out
    assert subprocess.run(["git", "-C", str(home / "robots/review-leads"), "rev-parse", "--abbrev-ref", "HEAD"],
                          capture_output=True, text=True).stdout.strip() == "main"


def test_a_robot_without_settings_is_not_switched_on(sandbox):
    root, home, env = sandbox
    install(sandbox)
    r = sh([str(home / ".local/bin/wr"), "on"], env, check=False)
    assert r.returncode != 0 and "robots import" in r.stderr
    assert not (root / "units" / "robot-wr.service.enabled").exists()


def tablet(root: Path, home: Path) -> None:
    """A pretend tablet: the robots' folders inside their Ubuntus, with memory, settings, keys and stop marks."""
    for distro, folder in (("worldreach", "worldreach"), ("review-leads", "review-leads"), ("clinicgrowth", "clinicgrowth"),
                           ("clinicgrowth", "clinicgrowth-intl")):
        d = root / "rootfs" / distro / "root" / folder
        d.mkdir(parents=True)
        git("init", "-q", cwd=d)
        (d / ".gitignore").write_text("data/\nsettings.txt\nsecrets/*\n!secrets/README.txt\n.venv/\nmarketing/own/\n")
        (d / "data" / "logs").mkdir(parents=True)
        (d / "data" / "backups").mkdir()
        (d / "secrets").mkdir()
        (d / "data" / "outreach.sqlite").write_bytes(b"SQLite format 3\x00 " + folder.encode())
        (d / "data" / "backups" / "old.sqlite").write_bytes(b"old")
        (d / "data" / "robot.stop").write_text("")
        (d / "data" / "robot-status.json").write_text(json.dumps({"heartbeat": 0, "jobs": {"emails": {"result": "ok"}}}))
        (d / "settings.txt").write_text(f"MAILBOX_1_PASSWORD=secret-{folder}\n")
        (d / "secrets" / "key.json").write_text('{"type": "service_account"}')
        (d / "code.py").write_text("print('the TABLET code')\n")             # tracked code: never brought over
        (d / ".venv").mkdir()
        (d / ".venv" / "python").write_text("tablet python")
    rl = root / "rootfs/review-leads/root/review-leads/data"
    (rl / "moved-out.txt").write_text("x")
    (rl / "robot-status.json").write_text(json.dumps({"scheduler": {"heartbeat": 0}}))
    pp = home / ".plant-parlour"
    (pp / "state").mkdir(parents=True)
    (pp / "venv").mkdir()
    (pp / "state" / "leadgen.sqlite").write_bytes(b"SQLite format 3\x00 pp")
    (pp / "settings.env").write_text("PP_SHEET_ID=abc\nGOOGLE_SERVICE_ACCOUNT_FILE=/root/.plant-parlour/service-account.json\n")
    (pp / "service-account.json").write_text("{}")
    (pp / "status.json").write_text(json.dumps({"scheduler": {"heartbeat": 1, "clean_stop": True}}))
    code = home / "plant-parlour-v2"
    code.mkdir(parents=True)
    git("init", "-q", cwd=code)
    (code / ".gitignore").write_text("marketing/own/\n")
    (code / "marketing" / "own").mkdir(parents=True)
    (code / "marketing" / "own" / "brochure.pdf").write_bytes(b"%PDF")


def export(sandbox, tablet_home: Path) -> Path:
    root, home, env = sandbox
    dl = root / "tablet-download"
    dl.mkdir()
    r = sh(["bash", str(KIT / "tablet/export.sh")], {**env, "HOME": str(tablet_home), "ROBOTS_EXPORT_DIR": str(dl),
                                                     "ROBOTS_EXPORT_WAIT": "10"}, input_="MOVE\n")
    assert "The robots on this tablet are OFF" in r.stdout, r.stdout + r.stderr
    (folder,) = list(dl.glob("robots-move-*"))
    return folder


def test_export_switches_each_robot_off_and_packs_its_memory_without_code_python_or_backups(sandbox):
    root, home, env = sandbox
    th = root / "tablet-home"
    tablet(root, th)
    folder = export(sandbox, th)
    assert sorted(p.name for p in folder.iterdir()) == ["ar.tar.gz", "cg.tar.gz", "cgw.tar.gz", "manifest.txt",
                                                       "pp-code.tar.gz", "pp-data.tar.gz", "wr.tar.gz"]
    log = (root / "tablet.log").read_text()
    for off in ("wr off", "ar off", "cg off", "cgw off", "pp stop"):
        assert off in log
    with tarfile.open(folder / "wr.tar.gz") as t:
        names = t.getnames()
    assert "./data/outreach.sqlite" in names and "./settings.txt" in names
    assert not any(".venv" in n or "data/backups" in n or n.startswith("./.git/") for n in names)
    with tarfile.open(folder / "pp-data.tar.gz") as t:
        assert not any(n.startswith("./venv") for n in t.getnames())
    assert (th / ".robots-moved-to-laptop").exists()


def test_export_needs_the_word_move(sandbox):
    root, home, env = sandbox
    th = root / "tablet-home"
    tablet(root, th)
    r = sh(["bash", str(KIT / "tablet/export.sh")], {**env, "HOME": str(th), "ROBOTS_EXPORT_DIR": str(root)},
           input_="yes\n", check=False)
    assert r.returncode != 0 and "nothing was changed" in r.stderr
    assert not (root / "tablet.log").exists()


def test_import_brings_only_the_robots_own_files_and_the_laptop_keeps_its_code(sandbox):
    root, home, env = sandbox
    install(sandbox)
    th = root / "tablet-home"
    tablet(root, th)
    folder = export(sandbox, th)
    moved = home / "Downloads" / folder.name
    folder.rename(moved)
    r = sh([str(home / ".local/bin/robots"), "import"], env)
    wr = home / "robots/worldreach"
    assert (wr / "settings.txt").read_text() == "MAILBOX_1_PASSWORD=secret-worldreach\n"
    assert oct((wr / "settings.txt").stat().st_mode)[-3:] == "600"
    assert (wr / "data/outreach.sqlite").read_bytes().endswith(b"worldreach")
    assert (wr / "code.py").read_text() == "print('the laptop code')\n"          # the laptop's code stays
    assert not (wr / "data/robot.stop").exists() and not (wr / "data/backups").exists()
    assert not (wr / ".venv/python").exists()
    assert (home / "robots/clinicgrowth-intl/settings.txt").read_text() == "MAILBOX_1_PASSWORD=secret-clinicgrowth-intl\n"
    ar = home / "robots/review-leads/data"
    assert not (ar / "moved-out.txt").exists()                                  # else AR would refuse to start
    assert json.loads((ar / "robot-status.json").read_text())["scheduler"]["heartbeat"] == 0
    pp = home / ".plant-parlour"
    assert f"GOOGLE_SERVICE_ACCOUNT_FILE={pp}/service-account.json" in (pp / "settings.env").read_text()
    assert (pp / "state/leadgen.sqlite").exists() and not (pp / "venv").exists()
    assert (home / "robots/plant-parlour-v2/marketing/own/brochure.pdf").exists()
    assert not moved.exists() and "Deleted" in r.stdout                           # it held the passwords
    # now the robots can be switched on (Plant Parlour's Python is made by install.sh, skipped in this sandbox)
    (pp / "venv/bin").mkdir(parents=True)
    (pp / "venv/bin/python").write_text("#!/bin/sh\n")
    (pp / "venv/bin/python").chmod(0o755)
    sh([str(home / ".local/bin/robots"), "on"], env)
    for rid in ("wr", "ar", "cg", "cgw", "pp"):
        assert (root / "units" / f"robot-{rid}.service.enabled").exists()
    status = sh([str(home / ".local/bin/robots"), "status"], env).stdout
    assert status.count(" ON ") == 5 and "AI helper: off" in status
    sh([str(home / ".local/bin/cg"), "off"], env)
    assert not (root / "units" / "robot-cg.service.enabled").exists()
    assert (root / "units" / "robot-cgw.service.enabled").exists()              # only that one


def test_import_refuses_while_the_robot_runs_and_a_damaged_copy(sandbox):
    root, home, env = sandbox
    install(sandbox)
    th = root / "tablet-home"
    tablet(root, th)
    folder = export(sandbox, th)
    (root / "units").mkdir(exist_ok=True)
    (root / "units" / "robot-wr.service.active").write_text("")
    r = sh(["python3", str(KIT / "import_tablet.py"), str(folder), "--keep"], env, check=False)
    assert r.returncode != 0 and "wr off" in r.stderr
    (root / "units" / "robot-wr.service.active").unlink()
    with open(folder / "cg.tar.gz", "ab") as fh:
        fh.write(b"broken")
    r = sh(["python3", str(KIT / "import_tablet.py"), str(folder), "--keep"], env, check=False)
    assert r.returncode != 0 and "cg.tar.gz" in r.stderr
    assert not (home / "robots/worldreach/settings.txt").exists()


def test_import_never_writes_outside_the_robots_folder(sandbox, tmp_path):
    root, home, env = sandbox
    install(sandbox)
    bad = tmp_path / "robots-move-bad"
    bad.mkdir()
    payload = tmp_path / "evil.txt"
    payload.write_text("x")
    with tarfile.open(bad / "wr.tar.gz", "w:gz") as t:
        t.add(payload, arcname="../../escaped.txt")
        t.add(payload, arcname="settings.txt")
        link = tarfile.TarInfo("data/link")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(link)
    import hashlib
    (bad / "manifest.txt").write_text(f"{hashlib.sha256((bad / 'wr.tar.gz').read_bytes()).hexdigest()}  wr.tar.gz\n")
    sh(["python3", str(KIT / "import_tablet.py"), str(bad), "--keep"], env)
    assert (home / "robots/worldreach/settings.txt").exists()
    assert not (home / "escaped.txt").exists() and not (home / "robots/escaped.txt").exists()
    assert not (home / "robots/worldreach/data/link").exists()


def test_the_stop_helper_asks_the_robot_to_stop_and_waits_for_it(tmp_path):
    import threading

    proc = subprocess.Popen(["sleep", "2"])
    threading.Thread(target=proc.wait, daemon=True).start()          # as systemd would, the robot's end is noticed
    stop = tmp_path / "data" / "robot.stop"
    subprocess.run(["bash", str(KIT / "robot-stop.sh"), str(stop), str(proc.pid)], check=True, timeout=30)
    assert stop.exists() and proc.poll() is not None


def test_scripts_parse():
    for f in ("install.sh", "robots.sh", "doctor.sh", "robot-stop.sh", "tablet/export.sh"):
        assert subprocess.run(["bash", "-n", str(KIT / f)]).returncode == 0, f


def test_the_way_back_laptop_export_then_tablet_import_and_the_laptop_stays_off(sandbox):
    root, home, env = sandbox
    install(sandbox)
    th = root / "tablet-home"
    tablet(root, th)
    folder = export(sandbox, th)
    folder.rename(home / "Downloads" / folder.name)
    robots = str(home / ".local/bin/robots")
    sh([robots, "import"], env)
    pp = home / ".plant-parlour"
    (pp / "venv/bin").mkdir(parents=True)
    (pp / "venv/bin/python").write_text("#!/bin/sh\n")
    (pp / "venv/bin/python").chmod(0o755)
    sh([robots, "on"], env)
    # the laptop learns something new while it runs
    (home / "robots/worldreach/data/outreach.sqlite").write_bytes(b"SQLite format 3\x00 learned on the laptop")
    r = sh([robots, "export"], env, input_="MOVE\n")
    assert "The robots on the laptop are OFF" in r.stdout
    assert not list((root / "units").glob("*.enabled"))
    back = r.stdout.split("robots-move-")[1].split(" ")[0]
    r = sh([str(home / ".local/bin/wr"), "on"], env, check=False)              # memory is on the tablet: refuses
    assert r.returncode != 0 and "twice" in r.stderr
    # on the tablet
    dl = root / "tablet-download"
    (home / "Downloads" / f"robots-move-{back}").rename(dl / f"robots-move-{back}")
    (root / "rootfs/review-leads/root/review-leads/data/moved-out.txt").unlink()
    r = sh(["bash", str(KIT / "tablet/import.sh")], {**env, "HOME": str(th), "ROBOTS_EXPORT_DIR": str(dl),
                                                     "ROBOTS_IMPORTER": str(KIT / "import_tablet.py")}, input_="MOVE\n")
    assert "Switch them on here" in r.stdout, r.stdout + r.stderr
    wr = root / "rootfs/worldreach/root/worldreach"
    assert (wr / "data/outreach.sqlite").read_bytes().endswith(b"learned on the laptop")
    assert (wr / "code.py").read_text() == "print('the TABLET code')\n"         # the tablet keeps its own code
    assert (th / ".plant-parlour/state/leadgen.sqlite").exists()
    assert not (dl / f"robots-move-{back}").exists() and not (th / ".robots-moved-to-laptop").exists()
    for upd in ("wr update", "ar update", "cg update", "cgw update", "pp update"):
        assert upd in (root / "tablet.log").read_text()

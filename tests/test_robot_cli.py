"""The robot's timetable, the commands' helpers, and the files a fresh tablet starts from."""
from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from outreach_helpers import Clock, FakeMailbox, box, engine, make_leads

from worldreach import cli, robot
from worldreach import settings as S
from worldreach.outreach import config as C
from worldreach.outreach.store import Store

ROOT = Path(__file__).resolve().parent.parent
IST = ZoneInfo("Asia/Kolkata")


def ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp()


def test_jobs_come_due_once_and_a_missed_one_is_caught_up_within_its_time():
    leads, emails = robot.JOBS["leads"], robot.JOBS["emails"]
    assert robot.due_slot(leads, {}, ts("2026-11-11 07:59"), None) is None
    slot = robot.due_slot(leads, {}, ts("2026-11-11 08:01"), None)
    assert slot == ts("2026-11-11 08:00")
    assert robot.due_slot(leads, {}, ts("2026-11-11 09:00"), slot) is None           # done for today
    assert robot.due_slot(leads, {}, ts("2026-11-11 13:30"), None) == slot            # tablet was off: still today's
    assert robot.due_slot(leads, {}, ts("2026-11-11 15:00"), None) is None            # too late: tomorrow
    assert robot.due_slot(emails, {}, ts("2026-11-11 10:40"), ts("2026-11-11 09:35")) == ts("2026-11-11 10:35")
    assert robot.due_slot(emails, {}, ts("2026-11-11 10:25"), ts("2026-11-11 09:35")) is None
    assert robot.next_slot(emails, {}, ts("2026-11-11 23:50")) == ts("2026-11-12 00:35")
    assert robot.due_slot(leads, {"ROBOT_LEADS_TIME": "21:15"}, ts("2026-11-11 21:16"), None) == ts("2026-11-11 21:15")


def test_emails_come_before_the_other_jobs_and_a_switched_off_job_never_runs():
    now = ts("2026-11-11 08:36")
    assert robot.pick_due(now, {}, {})[0].name == "emails"
    done = {"jobs": {"emails": {"slot": ts("2026-11-11 08:35")}}}
    assert robot.pick_due(now, done, {})[0].name == "clients"
    done["jobs"]["clients"] = {"slot": ts("2026-11-11 08:20")}
    assert robot.pick_due(now, done, {})[0].name == "update"
    assert robot.pick_due(now, done, {"ROBOT_AUTO_UPDATE": "no", "ROBOT_BACKUP": "no", "ROBOT_SUMMARY": "no", "ROBOT_LEADS": "no"}) is None


def test_no_email_run_is_started_while_every_market_sleeps(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "load", lambda *a, **k: {"MARKETS": "us,gb"})
    assert robot.office_hours_somewhere(ts("2026-11-11 21:00"))          # 15:30 in London, 10:30 in New York
    assert not robot.office_hours_somewhere(ts("2026-11-11 11:00"))      # 21:30 in Los Angeles, 5:30 in London
    assert not robot.office_hours_somewhere(ts("2026-11-14 21:00"))      # a Saturday


def test_cities_are_searched_market_by_market_and_one_under_way_is_finished_first(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path))
    order = cli.city_order(["us", "gb", "ie"])
    assert order[:4] == [("us", "austin"), ("gb", "manchester"), ("ie", "dublin"), ("us", "nashville")]
    assert len(order) == 30 + 14 + 4                 # 30 US cities since Columbus and Indianapolis (19 Dec 2026)
    assert cli.next_cities(["us", "gb"], 2) == [("us", "austin"), ("gb", "manchester")]
    (tmp_path / "us-austin.sqlite").write_bytes(b"")                   # searched before (and nothing open)
    assert cli.next_cities(["us", "gb"], 1) == [("gb", "manchester")]


def test_status_and_report_read_the_memory(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(S, "load", lambda *a, **k: {"MAILBOX_1": "gmail", "MAILBOX_1_ADDRESS": "sender1@gmail.com",
                                                    "MAILBOX_1_PASSWORD": "x", "MARKETS": "us", "LIVE": "yes"})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "outreach.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, leads=make_leads(30), max_emails=5).run()
    from worldreach.mail.base import InboxEvent

    mb.inbox.append(InboxEvent("reply", mb.to()[0], "positive", "Yes, send it"))
    clock.sleep(600)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=make_leads(30), max_emails=0).run()
    store.close()
    text = cli.status_text(clock.now())
    assert "LIVE" in text and "sender1@gmail.com (gmail): warm-up day-step 1 of 9, today 6 of 50" in text      # 5 first e-mails + the overview that went back
    assert "5 businesses written to" in text and "interested 1" in text
    data = cli.report_data(Store(str(tmp_path / "outreach.sqlite")), 14, "America/New_York", clock.now())
    assert data["total"]["first"] == 5 and data["total"]["positive"] == 1 and len(data["replies"]) == 1
    assert cli.cmd_report(cli.build_parser().parse_args(["report"])) == 0
    out = capsys.readouterr().out
    assert "Interested - answer these first (1)" in out and "20.0% interested" in out


def test_the_shipped_files_are_consistent():
    for sh in sorted((ROOT / "android").glob("*.sh")) + sorted((ROOT / "server").glob("*.sh")) + [ROOT / "scripts" / "run.sh"]:
        assert subprocess.run(["bash", "-n", str(sh)]).returncode == 0, sh
    o = C.load(ROOT / "config" / "outreach.toml")
    assert o["ramp"]["gmail"][:3] == [50, 100, 200] and o["ramp"]["gmail"][-1] == 500 and o["mode"] == "dry-run"
    example = S.read_file(ROOT / "settings-example.txt")
    assert example["LIVE"] == "no" and example["MARKETS"] == "us,gb,ie,ca" and "MAILBOX_1_PASSWORD" not in example
    assert S.mailboxes(example) == []                 # slots left empty are simply not there
    filled = {**example, **{f"MAILBOX_{i}_ADDRESS": f"m{i}@x.com" for i in (1, 2, 4, 5)}}
    boxes = S.mailboxes(filled)                       # 3 Gmail + 2 Outlook slots; number 3 left empty
    assert [(b.index, b.kind) for b in boxes] == [(1, "gmail"), (2, "gmail"), (4, "outlook"), (5, "outlook")]
    assert all(b.problem() for b in boxes)            # ... and each still needs its password / sign-in
    for code in ("us", "gb", "ie", "ca"):
        m = C.load_market(code)
        assert len(m.cities) == len(C.fleet(code)) and len({p for p in m.cities}) == len(m.cities)   # prefixes unique
    prefixes = [p for code in ("us", "gb", "ie", "ca") for p in C.load_market(code).cities]
    assert len(prefixes) == len(set(prefixes))
    # nothing personal in the repository: no phone number, no address, no password
    text = (ROOT / "settings-example.txt").read_text() + (ROOT / "marketing" / "brochure.json").read_text() + \
        (ROOT / "marketing" / "brochure-ads.json").read_text()
    assert not re.search(r"\+91[\s\d]{8,}|@gmail\.com", text)
    for name in ("brochure.pdf", "brochure-ads.pdf"):
        data = (ROOT / "marketing" / name).read_bytes()
        assert data.startswith(b"%PDF") and b"edition INT-" in data
        assert b"gmail" not in data                      # the copy in the code carries no contact details


def test_wr_pdf_takes_the_owner_s_own_copy_from_download(tmp_path, monkeypatch):
    from worldreach.outreach.engine import overview_pdf

    down = tmp_path / "Download"
    down.mkdir()
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DOWNLOAD_DIR", str(down))
    (tmp_path / "data").mkdir()
    o = C.load(ROOT / "config" / "outreach.toml")
    assert overview_pdf(o) == ROOT / "marketing" / "brochure-ads.pdf"      # the one that comes with the code
    assert cli.cmd_pdf(None) == 1
    (down / "Aurenflow-overview.pdf").write_bytes(b"%PDF-1.4 mine")
    assert cli.cmd_pdf(None) == 0
    assert overview_pdf(o).read_bytes() == b"%PDF-1.4 mine"


def test_wr_pdf_takes_the_newest_edition_whatever_the_phone_named_the_file(tmp_path, monkeypatch):
    import os
    from worldreach.outreach.engine import overview_pdf

    down = tmp_path / "Download"
    down.mkdir()
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DOWNLOAD_DIR", str(down))
    (tmp_path / "data").mkdir()
    new = down / "Aurenflow-brochure.pdf"
    new.write_bytes(b"%PDF-1.4 /Title (Aurenflow brochure, edition INT-2026-11e)")
    old = down / "Aurenflow-overview.pdf"
    old.write_bytes(b"%PDF-1.4 /Title (Aurenflow overview, edition INT-2026-11c)")
    os.utime(new, (1_000_000, 1_000_000))            # the older file on disk, but the newer edition
    assert cli.cmd_pdf(None) == 0
    o = C.load(ROOT / "config" / "outreach.toml")
    assert cli.pdf_edition(overview_pdf(o).read_bytes()) == "INT-2026-11e"


def test_wr_set_changes_one_setting_in_place(tmp_path):
    f = tmp_path / "settings.txt"
    f.write_text("SENDER_NAME=Ravik\nSENDER_PHONE=+91 1111\n#POSTAL_ADDRESS=old\nLIVE=no\n")
    cli.set_setting(f, "SENDER_PHONE", "+91 9000000000")
    cli.set_setting(f, "POSTAL_ADDRESS", "12 Park Street, Kolkata")
    cli.set_setting(f, "NOTIFY_EMAIL", "me@x.com")
    assert f.read_text() == ("SENDER_NAME=Ravik\nSENDER_PHONE=+91 9000000000\nPOSTAL_ADDRESS=12 Park Street, Kolkata\n"
                             "LIVE=no\nNOTIFY_EMAIL=me@x.com\n")
    assert S.read_file(f)["SENDER_PHONE"] == "+91 9000000000"


def test_the_watchdog_checks_in_every_ten_minutes_and_reports_a_failed_run(monkeypatch):
    from worldreach import robot

    calls = []
    monkeypatch.setattr(robot, "send_ping", lambda url, body="": calls.append((url, body)) or True)

    class Now:                                   # run the check-in at once instead of in the background
        def __init__(self, target, args, daemon):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)
    monkeypatch.setattr(robot.threading, "Thread", Now)
    monkeypatch.setitem(robot._watch, "last", 0.0)
    monkeypatch.setitem(robot._watch, "url", robot.heartbeat_url({"HEARTBEAT_URL": "https://hc-ping.com/abc/"}))
    robot.ping(now=1000.0)
    robot.ping(now=1300.0)                       # five minutes later: no second check-in yet
    robot.ping(now=1700.0)
    robot.ping("fail", "the e-mail run failed", now=1710.0)
    assert calls == [("https://hc-ping.com/abc", ""), ("https://hc-ping.com/abc", ""),
                     ("https://hc-ping.com/abc/fail", "the e-mail run failed")]
    assert robot.heartbeat_url({"HEARTBEAT_URL": "hc-ping.com/abc"}) == ""      # only a full https address
    monkeypatch.setitem(robot._watch, "url", "")
    robot.ping("fail", "x", now=5000.0)
    assert len(calls) == 3                       # not set up: nothing is sent anywhere


def test_the_weekend_lead_search_runs_only_on_saturdays_and_sundays():
    weekend = robot.JOBS["leads_weekend"]
    assert robot.due_slot(weekend, {}, ts("2026-12-04 15:05"), None) is None          # a Friday
    assert robot.due_slot(weekend, {}, ts("2026-12-05 15:05"), None) == ts("2026-12-05 15:00")
    assert robot.due_slot(weekend, {}, ts("2026-12-06 21:05"), None) == ts("2026-12-06 21:00")
    assert robot.next_slot(weekend, {}, ts("2026-12-06 22:00")) is None or \
        robot.next_slot(weekend, {}, ts("2026-12-06 22:00")) >= ts("2026-12-12 15:00")
    assert robot.command(weekend, {})[2:4] == ["leads", "--minutes"]


def test_wr_pdf_takes_the_ads_brochure_over_the_older_ones(tmp_path, monkeypatch):
    from worldreach.outreach.engine import overview_pdf

    down = tmp_path / "Download"
    down.mkdir()
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DOWNLOAD_DIR", str(down))
    (tmp_path / "data").mkdir()
    (down / "Aurenflow-brochure.pdf").write_bytes(b"%PDF-1.4 /Title (Aurenflow brochure, edition INT-2026-11e)")
    (down / "Aurenflow-Business-Ads-From-100-v1.pdf").write_bytes(
        b"%PDF-1.4 /Title (Aurenflow brochure, edition INT-2026-12a)")
    assert cli.cmd_pdf(None) == 0
    o = C.load(ROOT / "config" / "outreach.toml")
    assert cli.pdf_edition(overview_pdf(o).read_bytes()) == "INT-2026-12a"


def test_wr_set_adds_a_mailbox_and_asks_for_the_password_hidden(tmp_path, monkeypatch, capsys):
    import argparse
    import getpass

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    (tmp_path / "settings.txt").write_text("MAILBOX_3=gmail\nMAILBOX_3_ADDRESS=\nMAILBOX_3_PASSWORD=\n")
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "abcd efgh ijkl mnop")
    assert cli.cmd_set(argparse.Namespace(key="mailbox_3_address", value=["New.Box@Gmail.com"])) == 0
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_3_PASSWORD", value=[])) == 0
    out = capsys.readouterr().out
    assert "abcd" not in out and "hidden, 16 letters" in out
    saved = S.read_file(tmp_path / "settings.txt")
    assert saved["MAILBOX_3_ADDRESS"] == "new.box@gmail.com" and saved["MAILBOX_3_PASSWORD"] == "abcd efgh ijkl mnop"
    box3 = [b for b in S.mailboxes(saved) if b.index == 3][0]
    assert box3.password == "abcdefghijklmnop" and not box3.problem()
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_3", value=["yahoo"])) == 2
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_11_ADDRESS", value=["x@gmail.com"])) == 2


def test_a_job_that_found_no_internet_is_tried_again_every_few_minutes(monkeypatch, tmp_path):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path))
    clock = {"t": ts("2026-12-02 08:00")}
    monkeypatch.setattr(robot.time, "time", lambda: clock["t"])
    online = {"ok": False}
    monkeypatch.setattr(robot, "wait_for_internet", lambda *a, **k: online["ok"])
    monkeypatch.setattr(robot, "run_command", lambda *a, **k: 0)
    st = {}
    off = {"ROBOT_AUTO_UPDATE": "no", "ROBOT_BACKUP": "no", "ROBOT_LEADS": "no", "ROBOT_EMAILS": "no",
           "ROBOT_CLIENTS": "no", "ROBOT_HUNT": "no"}
    job, slot = robot.pick_due(clock["t"], st, off)
    assert job.name == "summary"
    robot.run_job(job, slot, off, st)                         # 08:00: the Wi-Fi is down
    assert "trying again" in st["jobs"]["summary"]["result"]
    clock["t"] += 60
    assert robot.pick_due(clock["t"], st, off) is None        # not in a tight loop
    clock["t"] += 300
    job, slot = robot.pick_due(clock["t"], st, off)           # five minutes later: the same 08:00 summary again
    assert job.name == "summary" and slot == ts("2026-12-02 08:00")
    online["ok"] = True
    robot.run_job(job, slot, off, st)                         # the Wi-Fi is back: done
    assert st["jobs"]["summary"]["result"] == "ok"
    clock["t"] += 600
    assert robot.pick_due(clock["t"], st, off) is None        # and not sent twice


def test_the_lead_search_and_its_e_mail_hunt_both_fit_in_the_jobs_time_limit(monkeypatch):
    for host in ("laptop", ""):
        monkeypatch.setenv("ROBOT_HOST", host)
        for name in ("leads", "leads_weekend"):
            job = robot.JOBS[name]
            cmd = robot.command(job, {})
            minutes, hunt = int(cmd[cmd.index("--minutes") + 1]), int(cmd[cmd.index("--hunt-minutes") + 1])
            assert minutes + hunt <= job.timeout_min - 10, (host, name, minutes, hunt)
    monkeypatch.setenv("ROBOT_HOST", "laptop")
    cmd = robot.command(robot.JOBS["leads"], {"ROBOT_LEAD_MINUTES": "45"})
    assert cmd[cmd.index("--minutes") + 1] == "45"                       # a shorter search asked for is kept


def test_the_morning_update_restarts_a_robot_that_runs_older_code_than_its_folder_holds(monkeypatch):
    heads = iter(["abc1234", "abc1234"])

    def fake_git(*args, **kw):
        out = next(heads) if args[0] == "rev-parse" else ""
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    monkeypatch.setattr(robot, "git", fake_git)
    monkeypatch.setattr(robot, "starts_cleanly", lambda: True)
    monkeypatch.setitem(robot._running, "commit", "old0001")
    result, updated = robot.do_update()
    assert updated and "abc1234" in result and "old0001" in result
    heads = iter(["abc1234", "abc1234"])
    monkeypatch.setitem(robot._running, "commit", "abc1234")
    assert robot.do_update() == ("ok: already the newest version", False)


def test_the_daily_backup_zips_the_city_lead_files_into_the_windows_folder_and_keeps_two(tmp_path, monkeypatch):
    import sqlite3
    import zipfile

    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv("WR_DATA_DIR", str(d))
    monkeypatch.setattr(robot, "data", lambda: d)
    win = tmp_path / "win"
    monkeypatch.setenv("ROBOT_BACKUP_DIR", str(win))
    for name in ("outreach.sqlite", "us-austin.sqlite", "gb-leeds.sqlite"):
        c = sqlite3.connect(str(d / name))
        c.execute("CREATE TABLE t(x)")
        c.execute("INSERT INTO t VALUES (?)", (name,))
        c.commit()
        c.close()
    for day in ("2026-12-19", "2026-12-20", "2026-12-21"):
        note = robot.backup_leads(ts(f"{day} 07:45"))
        assert note.startswith("lead files (2) zipped")
    zips = sorted(p.name for p in win.glob("leads-*.zip"))
    assert zips == ["leads-2026-12-20.zip", "leads-2026-12-21.zip"]                 # two days kept
    with zipfile.ZipFile(win / "leads-2026-12-21.zip") as z:
        assert sorted(z.namelist()) == ["gb-leeds.sqlite", "us-austin.sqlite"]     # not the memory: that has its own
    assert not (d / "backups" / ".leads-tmp").exists()
    monkeypatch.delenv("ROBOT_BACKUP_DIR")
    assert robot.backup_leads(ts("2026-12-22 07:45")) == ""                        # the tablet: nowhere to put it

"""The daily scorecard of the four e-mail robots and their agent team (owner, 23 Dec 2026: "measure against the
targets (10 clients by Thu Dec 24, 5-10% reply rate)").

    python -m worldreach.team.scorecard --robots ~/robots --out ~/robots/reports [--sheet]

Reads each robot's memory READ-ONLY (wr, wr2, wr3: data/outreach.sqlite; AR: data/outreach-in*.sqlite, one per
Gmail account) and writes, for today and the last 14 days:
    sent today, first e-mails, replies (people, not auto-replies), interested, bounces, reply rate;
    the team: first e-mails with a checked opening vs the standard, and the reply rate of each;
    the qualifier: businesses skipped;
    why the team fell back to the standard e-mail (the errors to patch), most common first.
A Markdown file per day in --out, and with --sheet one row per robot in the WorldReach Sheet's "Team Scorecard" tab.
Nothing is sent and nothing in the robots' memories is changed.
"""
from __future__ import annotations

import argparse
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TARGET_CLIENTS, TARGET_BY = 10, "2026-12-24"
TARGET_RATE = (0.05, 0.10)
TZ = "Asia/Kolkata"            # the owner's day
ROBOTS = [("wr", "Aurenflow International 1", "worldreach", ["data/outreach.sqlite"]),
          ("wr2", "Aurenflow International 2", "worldreach-2", ["data/outreach.sqlite"]),
          ("wr3", "Aurenflow International 3", "worldreach-3", ["data/outreach.sqlite"]),
          ("ar", "Aurenflow India", "review-leads", ["data/outreach-in.sqlite", "data/outreach-in-2.sqlite",
                                                      "data/outreach-in-3.sqlite"])]
HEAD = ["Date", "Robot", "Sent Today", "First E-mails (14 d)", "Replies (14 d)", "Interested (14 d)", "Reply Rate",
        "Bounces (14 d)", "Team Openings (14 d)", "Team Reply Rate", "Standard Reply Rate", "Skipped as Chain (14 d)",
        "Interested (all time)", "Top Fallback Reasons"]
NOT_A_PERSON = ("auto", "bounce", "unsure")


def _q(conn, sql, args=()):
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def one_store(path: Path, day_start: float, since: float) -> dict:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    out = Counter()
    out["sent_today"] = _q(conn, "SELECT COUNT(*) FROM sends WHERE sent_at >= ? AND status IN ('sent','invalid')",
                           (day_start,))[0][0]
    threads = _q(conn, "SELECT email, stage, reply_kind, first_sent FROM threads WHERE first_sent >= ?", (since,))
    out["first"] = len(threads)
    replied = {t["email"]: t["reply_kind"] for t in threads if t["reply_kind"] and t["reply_kind"] not in NOT_A_PERSON}
    out["replies"] = len(replied)
    out["interested"] = sum(1 for k in replied.values() if k == "positive")
    out["bounces"] = sum(1 for t in threads if t["stage"] == "bounced")
    out["interested_all"] = _q(conn, "SELECT COUNT(*) FROM threads WHERE reply_kind='positive'")[0][0]
    reasons = Counter()
    for r in _q(conn, "SELECT email, used, why FROM team_log WHERE at >= ?", (since,)):
        key = "team" if r["used"] == "team" else "standard"
        out[f"{key}_n"] += 1
        out[f"{key}_replied"] += 1 if r["email"] in replied else 0
        if key == "standard" and r["why"]:
            reasons[r["why"].split(":")[0].split("(")[0].strip()[:60]] += 1
    out["skipped"] = _q(conn, "SELECT COUNT(*) FROM qualified WHERE keep=0 AND at >= ?", (since,))[0][0] \
        if _q(conn, "SELECT 1 FROM sqlite_master WHERE name='qualified'") else 0
    conn.close()
    return {"n": out, "reasons": reasons}


def _rate(a, b) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


def build(robots_dir: Path, now: float | None = None) -> tuple[str, list[list]]:
    now = now or time.time()
    local = datetime.fromtimestamp(now, ZoneInfo(TZ))
    today, since = local.date().isoformat(), now - 14 * 86400
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()   # the owner's (India) day
    rows, lines = [], []
    total_interested = 0
    for rid, label, folder, dbs in ROBOTS:
        n, reasons = Counter(), Counter()
        for rel in dbs:
            p = robots_dir / folder / rel
            if p.is_file():
                r = one_store(p, day_start, since)
                n.update(r["n"])
                reasons.update(r["reasons"])
        total_interested += n["interested_all"]
        top = "; ".join(f"{k} ({v})" for k, v in reasons.most_common(3))
        rows.append([today, label, n["sent_today"], n["first"], n["replies"], n["interested"],
                     _rate(n["replies"], n["first"]), n["bounces"], n["team_n"],
                     _rate(n["team_replied"], n["team_n"]), _rate(n["standard_replied"], n["standard_n"]),
                     n["skipped"], n["interested_all"], top])
        lines.append(f"| {label} | {n['sent_today']} | {n['first']} | {n['replies']} | {n['interested']} | "
                     f"{_rate(n['replies'], n['first'])} | {n['bounces']} | {n['team_n']} / {n['standard_n']} | "
                     f"{_rate(n['team_replied'], n['team_n'])} / {_rate(n['standard_replied'], n['standard_n'])} | "
                     f"{n['skipped']} | {top or '-'} |")
    days_left = (datetime.fromisoformat(TARGET_BY).date() - local.date()).days
    md = [f"# Robots scorecard, {today}", "",
          f"Targets: {TARGET_CLIENTS} clients by {TARGET_BY} ({days_left} day(s) left); reply rate "
          f"{TARGET_RATE[0]:.0%}-{TARGET_RATE[1]:.0%}. Interested replies so far, all robots, all time: "
          f"**{total_interested}** (a client is counted only when the owner closes one).", "",
          "| Robot | Sent today (India day) | First e-mails 14 d | Replies | Interested | Reply rate | Bounces | "
          "Team / standard openings | Reply rate team / standard | Skipped as chain | Why the standard went |",
          "|---|---|---|---|---|---|---|---|---|---|---|", *lines, "",
          "Replies are people (automatic replies and bounces are not counted). Reply rates over 14 days are low while "
          "the newest e-mails have had no time to be answered."]
    return "\n".join(md) + "\n", rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m worldreach.team.scorecard")
    ap.add_argument("--robots", default=str(Path.home() / "robots"))
    ap.add_argument("--out", default=str(Path.home() / "robots" / "reports"))
    ap.add_argument("--sheet", action="store_true", help="also add the rows to the WorldReach Sheet")
    a = ap.parse_args(argv)
    md, rows = build(Path(a.robots).expanduser())
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"scorecard-{rows[0][0]}.md"
    f.write_text(md, encoding="utf-8")
    print(md)
    print(f"written: {f}")
    if a.sheet:
        from leadgen.sheets import SheetsClient, _tab_ref

        from .. import settings as S
        settings = S.load(Path(a.robots).expanduser() / "worldreach" / "settings.txt")
        S.export(settings)
        c = SheetsClient(settings.get("WR_SHEET_ID", ""))
        name = "Team Scorecard"
        if name not in c.tabs():
            c.batch_update([{"addSheet": {"properties": {"title": name, "gridProperties": {
                "rowCount": 2000, "columnCount": len(HEAD), "frozenRowCount": 1}}}}])
            c.update_values(f"{_tab_ref(name)}!A1", [HEAD])
        c.append_values(f"{_tab_ref(name)}!A1", rows)
        print(f"Sheet: {len(rows)} row(s) added to '{name}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

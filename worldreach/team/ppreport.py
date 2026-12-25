"""Plant Parlour's daily report (the owner, 25 Dec 2026: "i also want reports every day for plant parlour").

Reads Plant Parlour's own files and changes none of them: the outreach memory (state/outreach.sqlite, opened
read-only), the lead finder's daily report (state/reports/report-<day>.json) and the scheduler's status.json.
Writes ~/robots/reports/pp-<day>.md and, with --email, e-mails the same text to Plant Parlour's
OUTREACH_NOTIFY_EMAIL from its own Gmail (the settings in settings.env; nothing secret is printed or stored).

    python -m worldreach.team.ppreport --email
"""
from __future__ import annotations

import argparse
import json
import smtplib
import sqlite3
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
JOBS = ("outreach", "followup", "daily", "backup", "update")


def read_settings(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _q(conn, sql, args=(), default=0):
    try:
        row = conn.execute(sql, args).fetchone()
        return row[0] if row and row[0] is not None else default
    except sqlite3.Error:
        return default


def _when(ts) -> str:
    return datetime.fromtimestamp(ts, IST).strftime("%d %b %H:%M") if ts else "never"


def build(home: Path, now: float | None = None) -> tuple[str, str]:
    """(subject, body) for the India day that ends now."""
    now = time.time() if now is None else now
    local = datetime.fromtimestamp(now, IST)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    day = start.date().isoformat()
    since = (start - timedelta(days=1)).timestamp()        # the last 24 hours and today
    lines = [f"Plant Parlour - daily report for {day} (India time, made {local:%H:%M})", ""]

    sent = bounced = failed = active = replied = positive = opted = due_today = total_threads = 0
    replies_24h: list[tuple] = []
    db = home / "state" / "outreach.sqlite"
    if db.exists():
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        ts = start.timestamp()
        sent = _q(conn, "SELECT COUNT(*) FROM sends WHERE sent_at>=? AND status IN ('sent','invalid')", (ts,))
        bounced = _q(conn, "SELECT COUNT(*) FROM sends WHERE sent_at>=? AND status='bounced'", (ts,))
        failed = _q(conn, "SELECT COUNT(*) FROM sends WHERE sent_at>=? AND status='failed'", (ts,))
        first = _q(conn, "SELECT COUNT(*) FROM sends WHERE sent_at>=? AND step=0 AND status IN ('sent','invalid')", (ts,))
        total_threads = _q(conn, "SELECT COUNT(*) FROM threads")
        active = _q(conn, "SELECT COUNT(*) FROM threads WHERE stage='active'")
        replied = _q(conn, "SELECT COUNT(*) FROM threads WHERE stage='replied'")
        opted = _q(conn, "SELECT COUNT(*) FROM threads WHERE stage='opted_out'")
        positive = _q(conn, "SELECT COUNT(*) FROM replies WHERE kind='positive'")
        due_today = _q(conn, "SELECT COUNT(*) FROM threads WHERE stage='active' AND next_due IS NOT NULL AND next_due<?",
                       ((start + timedelta(days=1)).timestamp(),))
        try:
            replies_24h = conn.execute("SELECT kind, COUNT(*) FROM replies WHERE received_at>=? GROUP BY kind",
                                       (since,)).fetchall()
        except sqlite3.Error:
            replies_24h = []
        conn.close()
        lines += ["E-mails today",
                  f"- sent: {sent} ({first} first e-mails, {sent - first} follow-ups); bounced: {bounced}; failed: {failed}",
                  f"- follow-ups due by tonight: {due_today}",
                  "- replies in the last 24 hours: " + (", ".join(f"{k} {n}" for k, n in replies_24h) or "none"),
                  f"- all time: {total_threads} businesses written to, {active} in follow-up, {replied} replied, "
                  f"{positive} interested, {opted} opted out", ""]
    else:
        lines += ["E-mails: the outreach memory was not found.", ""]

    rep = home / "state" / "reports" / f"report-{day}.json"
    if not rep.exists():
        older = sorted((home / "state" / "reports").glob("report-*.json"))
        rep = older[-1] if older else rep
    if rep.exists():
        d = json.loads(rep.read_text(encoding="utf-8"))
        pp = d.get("plan_progress") or {}
        lines += [f"Lead finder ({d.get('date')})",
                  f"- {d.get('status')}; new leads: {d.get('new_leads_today', 0)}; leads in total: {d.get('leads_total', 0)}",
                  f"- search plan: day {d.get('plan_day')}, {pp.get('percent', 0)}% done "
                  f"({pp.get('parts_done', 0)} of {pp.get('parts_total', 0)} parts)"]
        if pp.get("percent", 0) >= 100 and not d.get("new_leads_today"):
            lines.append("- NOTE: the search plan is finished and no new leads came in - Plant Parlour needs a new area")
        for w in d.get("warnings") or []:
            lines.append(f"- warning: {w}")
        lines.append("")

    st_path = home / "status.json"
    problems = []
    if st_path.exists():
        st = json.loads(st_path.read_text(encoding="utf-8"))
        sch = st.get("scheduler") or {}
        beat = sch.get("heartbeat") or 0
        lines += ["Robot", f"- scheduler heartbeat: {_when(beat)}" + ("" if now - beat < 900 else "  <- STOPPED?")]
        for name in JOBS:
            j = (st.get("jobs") or {}).get(name)
            if not j:
                continue
            ok = j.get("last_code") in (0, None)
            lines.append(f"- {name}: last run {_when(j.get('last_finished'))}, "
                         f"{'ok' if ok else 'problem (exit code %s)' % j.get('last_code')}, last ok {_when(j.get('last_ok'))}")
            if not ok:
                problems.append(name)
        lines.append("")

    log = home / "logs" / f"{day}.log"
    if log.exists():
        notes = [ln.strip().strip('",') for ln in log.read_text(encoding="utf-8", errors="replace").splitlines()
                 if "no e-mails sent" in ln or "Traceback" in ln]
        if notes:
            lines += ["From today's log"] + [f"- {n[:220]}" for n in dict.fromkeys(notes)][-5:] + [""]

    flag = " - needs a look" if problems or bounced > max(2, sent // 10) else ""
    subject = f"Plant Parlour daily report {day}: {sent} sent, {bounced} bounced{flag}"
    return subject, "\n".join(lines)


def send(home: Path, subject: str, body: str) -> str:
    s = read_settings(home / "settings.env")
    addr, pw = s.get("OUTREACH_GMAIL_ADDRESS", ""), s.get("OUTREACH_GMAIL_APP_PASSWORD", "")
    to = s.get("OUTREACH_NOTIFY_EMAIL", "") or addr
    if not (addr and pw and to):
        return "not e-mailed: Plant Parlour's Gmail settings are missing"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = f"Plant Parlour robot <{addr}>", to, subject
    msg.set_content(body)
    last = ""
    for attempt in range(3):
        try:
            with smtplib.SMTP("smtp.gmail.com", 587, timeout=60) as smtp:
                smtp.starttls()
                smtp.login(addr, pw.replace(" ", ""))
                smtp.send_message(msg)
            return "e-mailed"
        except (OSError, smtplib.SMTPException) as exc:
            last = type(exc).__name__
            time.sleep(20 * (attempt + 1))
    return f"not e-mailed: {last}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m worldreach.team.ppreport")
    ap.add_argument("--home", default=str(Path.home() / ".plant-parlour"))
    ap.add_argument("--out", default=str(Path.home() / "robots" / "reports"))
    ap.add_argument("--email", action="store_true", help="also e-mail it to Plant Parlour's OUTREACH_NOTIFY_EMAIL")
    a = ap.parse_args(argv)
    home = Path(a.home)
    subject, body = build(home)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    day = datetime.now(IST).date().isoformat()
    (out / f"pp-{day}.md").write_text(subject + "\n\n" + body + "\n", encoding="utf-8")
    print(subject)
    print(body)
    if a.email:
        print(send(home, subject, body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""The owner's daily e-mail: what the last 24 hours brought (the robot sends it every morning,  wr summary  shows it).

"Delivered" means: sent and not bounced. Whether an e-mail landed in the inbox or in spam cannot be known without a
tracking pixel, and a tracking pixel itself sends cold e-mail to spam.
"""
from __future__ import annotations

from datetime import datetime

from leadgen.util import get_tz

from . import ramp

KINDS = ("positive", "other", "negative")


def summary_data(store, start: float, end: float) -> dict:
    """Counts of one time window, from the outreach memory (data/outreach.sqlite)."""
    d = {"first": 0, "followup": 0, "bounced": 0, "not_found": 0, "blocked": 0, "positive": 0, "other": 0,
         "negative": 0, "per_box": {}, "hot": []}
    # "own" = one of this robot's conversations; a mailbox's history carried over from a clinic robot (robots intl go)
    # counts for the mailbox's own lines (its real traffic) but not as this robot's e-mails
    for r in store.q("SELECT mailbox, step, status, EXISTS (SELECT 1 FROM threads t WHERE t.email = sends.email) AS own "
                     "FROM sends WHERE sent_at >= ? AND sent_at <= ?", (start, end)):
        box = d["per_box"].setdefault((r["mailbox"] or "").lower(), {"sent": 0, "bounced": 0})
        if r["status"] in ("sent", "invalid") and r["step"] >= 1:
            if r["own"]:
                d["first" if r["step"] == 1 else "followup"] += 1
            box["sent"] += 1
        if r["status"] in ("invalid", "bounced", "blocked"):
            d["bounced"] += 1
            box["bounced"] += 1
            d["blocked" if r["status"] == "blocked" else "not_found"] += 1
    # a message the mail server refused as spam while sending (it pauses the mailbox; ramp.on_blocked)
    d["blocked"] += store.q("SELECT COUNT(*) AS n FROM events WHERE kind='pause' AND at >= ? AND at <= ? "
                            "AND detail LIKE '%blocked a message as spam%'", (start, end))[0]["n"]
    names = {r["email"]: r for r in store.q("SELECT email, business, lead_id FROM threads")}
    for r in store.q("SELECT email, kind, snippet, received_at FROM replies WHERE received_at >= ? AND received_at <= ? "
                     "ORDER BY received_at", (start, end)):
        if r["kind"] not in KINDS:
            continue                        # out-of-office answers are no replies
        d[r["kind"]] += 1
        if r["kind"] in ("positive", "other"):
            t = names.get(r["email"])
            d["hot"].append({"kind": r["kind"], "email": r["email"], "business": t["business"] if t else "",
                             "text": " ".join(str(r["snippet"] or "").split())[:220]})
    d["sent"] = d["first"] + d["followup"]
    d["delivered"] = max(0, d["sent"] - d["bounced"])
    d["replies"] = d["positive"] + d["other"] + d["negative"]
    return d


def totals(store) -> dict:
    t = {"businesses": 0, "emails": 0, "replies": 0, "positive": 0}
    t["businesses"] = store.q("SELECT COUNT(*) AS n FROM threads WHERE step >= 1")[0]["n"]
    t["emails"] = store.q("SELECT COUNT(*) AS n FROM sends WHERE status IN ('sent','invalid') AND "
                          "EXISTS (SELECT 1 FROM threads t WHERE t.email = sends.email)")[0]["n"]
    for r in store.q("SELECT kind, COUNT(DISTINCT email) AS n FROM replies GROUP BY kind"):
        if r["kind"] in KINDS:
            t["replies"] += r["n"]
            if r["kind"] == "positive":
                t["positive"] = r["n"]
    return t


def reply_rate_7d(store, now: float) -> tuple[int, int]:
    """(businesses that replied in person, businesses first written to) over the last 7 days. Automatic answers are
    not stored as replies, so they never count."""
    since = now - 7 * 86400
    written = store.q("SELECT COUNT(DISTINCT email) AS n FROM sends WHERE step=1 AND status IN ('sent','invalid') "
                      "AND sent_at >= ?", (since,))[0]["n"]
    replied = store.q("SELECT COUNT(DISTINCT email) AS n FROM replies WHERE kind IN ('positive','other','negative') "
                      "AND received_at >= ?", (since,))[0]["n"]
    return replied, written


def reply_rate_by_offer(store, now: float, days: int = 30) -> list[tuple[str, int, int]]:
    """[(offer, businesses that replied in person, businesses first written to)] over the last `days` days, the
    most written-to offer first: which offer gets answered (templates.OFFERS and each kind's own offer)."""
    since = now - days * 86400
    rows = store.q(
        "SELECT COALESCE(t.offer, '') AS offer, COUNT(DISTINCT t.email) AS written, "
        "COUNT(DISTINCT CASE WHEN r.kind IN ('positive','other','negative') THEN t.email END) AS replied "
        "FROM threads t LEFT JOIN replies r ON r.email = t.email "
        "WHERE t.step >= 1 AND t.first_sent >= ? GROUP BY COALESCE(t.offer, '') ORDER BY written DESC", (since,))
    return [(r["offer"] or "earlier e-mails", r["replied"], r["written"]) for r in rows]


BENCHMARK, AIM = 5.0, 10.0      # reply rate per robot, in % (the owner, 11 Dec 2026)


def robot_name(o: dict) -> str:
    """The robot's name for the owner: "Aurenflow International 2 (wr2)"; plain WorldReach for the first robot when
    it has no territory (the way it always was)."""
    r = o.get("robot") or {}
    if not r or (r.get("id") == "wr" and o.get("territory") is None):
        return "WorldReach"
    return f"{r['label']} ({r['id']})"


def pct(part: int, whole: int) -> str:
    return f" ({100 * part / whole:.0f}%)" if whole else ""


def summary_email(store, o: dict, boxes: list, now: float, *, tz: str, live: bool, leads: list | None = None,
                  robot_lines: list[str] | None = None) -> tuple[str, str]:
    """(subject, body) of the daily summary for the 24 hours before `now`."""
    zone = get_tz(tz)
    start = now - 86400
    d = summary_data(store, start, now)
    t = totals(store)
    when = (f"{datetime.fromtimestamp(start, zone):%a %d %b %H:%M} to {datetime.fromtimestamp(now, zone):%a %d %b %H:%M}"
            f" ({tz} time)")
    name = robot_name(o)
    lines = [f"{name} - the last 24 hours, {when}", ""]
    if not live:
        lines += ["NOTE: sending is OFF (dry-run). Nothing goes out until you type  wr set LIVE yes", ""]
    lines += [f"E-mails sent:        {d['sent']}  (first e-mails {d['first']}, follow-ups {d['followup']})",
              f"Delivered:           {d['delivered']}{pct(d['delivered'], d['sent'])}  (sent and not bounced)",
              f"Bounced:             {d['bounced']}{pct(d['bounced'], d['sent'])}",
              f"  address not found: {d['not_found']}",
              f"  blocked by Gmail or another mail server as spam (5.7.1): {d['blocked']}",
              f"Replies:             {d['replies']}",
              f"Positive replies:    {d['positive']}  (interested)",
              f"Other replies:       {d['other']}  (questions - read and answer)",
              f"Not interested:      {d['negative']}  (removed, nothing to do)", ""]
    replied, written = reply_rate_7d(store, now)
    rate = 100 * replied / written if written else 0.0
    verdict = ("at or above the aim" if rate >= AIM else "at or above the benchmark" if rate >= BENCHMARK
               else "below the benchmark")
    lines += [f"Reply rate, last 7 days: {rate:.1f}% ({replied} of {written} businesses written to) - "
              f"benchmark {BENCHMARK:.0f}%, aim {AIM:.0f}%: {verdict}", ""]
    offers = reply_rate_by_offer(store, now)
    if len(offers) > 1 or (offers and offers[0][0] != "earlier e-mails"):
        lines.append("Replies by offer, last 30 days:")
        lines += [f"- {name}: {r} of {w}{pct(r, w)}" for name, r, w in offers]
        lines.append("")
    if o.get("plan"):
        lines += [f"Sending plan: {o['plan']} (settings: SENDING_PLAN)", ""]
    if d["hot"]:
        lines.append("Answer these today, from the mailbox they wrote to:")
        for h in d["hot"]:
            label = "INTERESTED" if h["kind"] == "positive" else "question"
            lines.append(f"- {h['business'] or h['email']} ({h['email']}) - {label}: {h['text']}")
        lines.append("")
    day = datetime.fromtimestamp(now, get_tz(o["email"]["day_tz"])).date().isoformat()
    lines.append(f"Mailboxes ({len(boxes)}):")
    for box in boxes:
        info = ramp.describe(store, o, box, day, now)
        mine = d["per_box"].get(box.key, {"sent": 0, "bounced": 0})
        steps = info["steps"]
        top = steps[min(info["step"] - 1, len(steps) - 1)] if steps else 0
        state = (f"PAUSED until {datetime.fromtimestamp(info['paused_until'], zone):%a %H:%M} - {info['pause_reason']}"
                 if info["paused_until"] else "sending normally")
        lines.append(f"- {box.address}: {mine['sent']} sent, {mine['bounced']} bounced; warm-up day {info['step']} "
                     f"(up to {top} a day); {state}")
    lines += ["", f"Since the start: {t['businesses']} businesses written to, {t['emails']} e-mails, "
                  f"{t['replies']} replied{pct(t['replies'], t['businesses'])}, {t['positive']} interested."]
    if leads:
        found = sum(e for *_, e, _p in leads)
        lines.append(f"Businesses found with an e-mail address: {found:,} in {len(leads)} "
                     f"{'city' if len(leads) == 1 else 'cities'}.")
    if robot_lines:
        lines += ["", "Robot:"] + [f"- {x}" for x in robot_lines]
    lines += ["", "On the tablet:  wr report  lists every reply,  wr status  shows the robot."]
    subject = (f"{name} daily: {d['sent']} sent, {d['replies']} "
               f"{'reply' if d['replies'] == 1 else 'replies'}, {d['positive']} interested")
    return subject, "\n".join(lines)

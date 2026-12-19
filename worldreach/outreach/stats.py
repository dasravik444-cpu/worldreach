"""data/stats.json: a small file with the robot's numbers, rewritten after every e-mail run (owner, 19 Dec 2026: for
his desktop widget, built separately - it only reads this file).

    {"robot": "wr2", "label": "Aurenflow International 2", "updated": "2026-12-19T18:35:02+05:30", "updated_ts": ...,
     "sent":           {"24h": 41, "total": 2908},   e-mails that left (first e-mails and follow-ups)
     "businesses":     {"24h": 30, "total": 1834},   businesses written to (first e-mails)
     "replies":        {"24h": 2,  "total": 5},      replies from a person (automatic answers and bounces not counted)
     "interested":     {"24h": 1,  "total": 1},      replies that say yes / tell me more
     "clients_closed": {"24h": 0,  "total": 0}}      businesses the owner marked as a client in the Sheet

A client is closed when the owner types Customer, Client, Signed, Won or Closed (any case, any words after it) into
the Status cell of a business this robot wrote to. The robot notes the day it first sees that; the file counts them.
The file is written to a temporary name and renamed, so a reader never sees half a file.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from .. import settings as S

CLOSED_RE = re.compile(r"^\s*(customer|client|signed|won|closed)\b", re.I)
SCHEMA = "CREATE TABLE IF NOT EXISTS closed (lead_key TEXT PRIMARY KEY, business TEXT, status TEXT, at REAL NOT NULL)"
REPLY_KINDS = ("positive", "other", "negative")
OWN = "EXISTS (SELECT 1 FROM threads t WHERE t.email = sends.email)"


def path() -> Path:
    return S.data_dir() / "stats.json"


def note_closed(store, leads, now: float | None = None) -> int:
    """Record the businesses (written to by this robot) whose Sheet Status says they became clients. New ones only."""
    now = time.time() if now is None else now
    store.conn.execute(SCHEMA)
    mine = {r["lead_key"] for r in store.q("SELECT DISTINCT lead_key FROM threads")}
    added = 0
    for lead in leads:
        if lead.key in mine and CLOSED_RE.match(lead.status or ""):
            cur = store.conn.execute("INSERT OR IGNORE INTO closed(lead_key, business, status, at) VALUES(?,?,?,?)",
                                     (lead.key, lead.business, lead.status, now))
            added += cur.rowcount or 0
    return added


def numbers(store, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    since = now - 86400
    store.conn.execute(SCHEMA)
    kinds = ",".join(f"'{k}'" for k in REPLY_KINDS)
    # name -> (table and condition, the column with the time)
    q = {
        # only this robot's own conversations: a mailbox's history carried over from the clinic robot (its warm-up)
        # is not counted as this robot's e-mails
        "sent": (f"sends WHERE status IN ('sent','bounced') AND {OWN}", "sent_at"),
        "businesses": (f"sends WHERE status IN ('sent','bounced') AND step=1 AND {OWN}", "sent_at"),
        "replies": (f"replies WHERE kind IN ({kinds})", "received_at"),
        "interested": ("replies WHERE kind='positive'", "received_at"),
        "clients_closed": ("closed WHERE 1=1", "at"),
    }
    return {name: {"24h": int(store.scalar(f"SELECT COUNT(*) FROM {where} AND {col} >= ?", (since,), 0) or 0),
                   "total": int(store.scalar(f"SELECT COUNT(*) FROM {where}", (), 0) or 0)}
            for name, (where, col) in q.items()}


def write(store, o: dict, now: float | None = None, dest: Path | None = None) -> Path:
    now = time.time() if now is None else now
    r = o.get("robot") or {}
    doc = {"robot": r.get("id", "wr"), "label": r.get("label", ""), "mode": o.get("mode", ""),
           "updated": datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"),
           "updated_ts": int(now), **numbers(store, now)}
    dest = dest or path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    os.replace(tmp, dest)
    return dest

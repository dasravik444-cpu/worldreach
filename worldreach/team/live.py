"""The agent team in LIVE first e-mails (owner, 23 Dec 2026: "researcher, qualifier, writer for the opening only, and
the checker gating every e-mail. If an opening fails the check, the standard e-mail goes out").

Switched on by settings.txt TEAM=yes (off by default). For each first e-mail:

    qualifier   outreach/qualify.py has already run in engine._pick (QUALIFIER=yes); its verdict is noted here
    researcher  agents.research: ONE checked fact from the business's own website, with its exact sentence and page
    writer      agents.write: ONE opening sentence around that fact (Gemini when its key works, else the laptop's model)
    checker     agents.check: rules plus the laptop's model as a second reader; any problem -> the standard e-mail

Only the opening sentence ({intro}) can change; greeting, offer, question, signature and footer stay word for word.
When the intro is the sentence about what we saw on their website (templates.SEEN, the reason for the offer), it is
kept, and the team's sentence goes in front of it: the offer depends on that sentence. Everything the team found goes into the table team_log and the Sheet's
"Agent Team" tab, sent or not. The team has a time budget per run, so it never holds up the sending for long; past
it, the standard e-mail goes.
"""
from __future__ import annotations

import os
import re
import time

from ..outreach import templates as T

TEAM_BUDGET_S = 420          # seconds of team work per robot run (the laptop's model answers in ~5-30 s)
MAX_PER_RUN = 12             # team openings tried per run; the rest get the standard e-mail

SCHEMA = """CREATE TABLE IF NOT EXISTS team_log(
    lead_key TEXT PRIMARY KEY, at REAL, day TEXT, lead_id TEXT, business TEXT, website TEXT, email TEXT,
    mailbox TEXT, msgid TEXT, fit TEXT, fit_why TEXT, fact TEXT, quote TEXT, page TEXT, opening TEXT, writer TEXT,
    used TEXT, why TEXT)"""


def enabled(settings_flag: bool) -> bool:
    return bool(settings_flag) and os.environ.get("TEAM_OFF", "").strip().lower() not in ("1", "yes", "true")



def _kind(warning: str) -> str:
    """A lint warning without its numbers ("93 words: keep it under 89" and "91 words: ..." are one kind)."""
    return re.sub(r"\d+", "#", warning)

class LiveTeam:
    def __init__(self, store, o: dict, *, clock=time.monotonic, agents=None, lint_fn=None,
                 budget_s: float = TEAM_BUDGET_S, max_per_run: int = MAX_PER_RUN):
        from ..mail.lint import lint
        from . import agents as A
        self.store, self.o, self.clock = store, o, clock
        self.A = agents or A
        self.lint = lint_fn or lint
        self.budget_s, self.max_per_run = budget_s, max_per_run
        self.started: float | None = None
        self.tried = 0
        self.pending: dict[str, dict] = {}     # lead key -> what the team did, until the e-mail is recorded
        self.stats = {"team": 0, "standard": 0}
        with store.tx():
            store.conn.execute(SCHEMA)

    # ------------------------------------------------------------------ one first e-mail
    def first_email(self, lead, o: dict, mailbox_name: str) -> tuple[str, str]:
        """(subject, body) for a first e-mail: the team's opening when it passed every check, else the standard."""
        subject, body = T.first_email(lead, o, mailbox_name=mailbox_name)
        rec = self.pending.get(lead.key)
        if rec is None:
            rec = self._work(lead, o, subject, body, mailbox_name)
            self.pending[lead.key] = rec
        if rec.get("opening") and rec["used"] == "team":
            intro = T.context(lead, o, mailbox_name=mailbox_name)["intro"]
            if intro in body:
                return subject, body.replace(intro, _join(rec, intro), 1)
            rec.update(used="standard", why="the standard opening was not found in the e-mail")
        return subject, body

    def _work(self, lead, o, subject, body, mailbox_name) -> dict:
        rec = {"fit": "", "fit_why": "", "fact": "", "quote": "", "page": "", "opening": "", "writer": "",
               "used": "standard", "why": "", "keep_intro": False}
        row = self.store.conn.execute("SELECT keep, why FROM qualified WHERE lead_key=?", (lead.key,)).fetchone() \
            if self._has_table("qualified") else None
        if row is not None:
            rec["fit"], rec["fit_why"] = ("keep" if row[0] else "skip"), str(row[1] or "")
        # the sentence about what we saw on their website (templates.SEEN) is the reason for the offer: it stays, and
        # the team's sentence goes in front of it
        rec["keep_intro"] = T.offer_for(lead, o) in T.SEEN
        if not lead.website:
            rec["why"] = "no website to research"
            return rec
        if self.started is None:
            self.started = self.clock()
        if self.tried >= self.max_per_run or self.clock() - self.started > self.budget_s:
            rec["why"] = "team time for this run used up"
            return rec
        self.tried += 1
        try:
            fact = self.A.research(lead)
            fact.pop("_pages", None)
            rec.update(quote=fact.get("quote", ""), page=fact.get("url", ""), fact=fact.get("fact", ""))
            if not fact.get("fact"):
                rec["why"] = "researcher: " + (fact.get("why") or "no fact found")
                return rec
            ctx = T.context(lead, o, mailbox_name=mailbox_name)
            w = self.A.write(lead, fact, ctx["intro"])
            rec.update(opening=w.get("opening", ""), writer=w.get("by", ""))
            if not rec["opening"]:
                rec["why"] = w.get("why") or "writer: no opening"
                return rec
            team_body = body.replace(ctx["intro"], _join(rec, ctx["intro"]), 1)
            # Only what the team's sentence adds may stop it: a warning the standard e-mail has as well (its
            # subject's length, say) goes out either way, so it must not send the standard instead (25 Dec 2026).
            base = {_kind(w) for w in self.lint(subject, body, footer=ctx["footer"])}
            c = self.A.check(lead, fact, rec["opening"], team_body, ctx["footer"],
                             lambda b: [w for w in self.lint(subject, b, footer=ctx["footer"]) if _kind(w) not in base])
            if c.get("ok"):
                rec["used"] = "team"
            else:
                rec["why"] = "checker: " + "; ".join(c.get("problems") or ["failed"])
        except Exception as exc:  # noqa: BLE001 - the team must never stop an e-mail
            rec["why"] = f"team error: {type(exc).__name__}: {exc}"[:300]
        return rec

    def _has_table(self, name: str) -> bool:
        return self.store.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                                       (name,)).fetchone() is not None

    # ------------------------------------------------------------------ after the send
    def sent(self, lead, email: str, mailbox: str, msgid: str, day: str, now: float) -> None:
        rec = self.pending.pop(lead.key, None)
        if rec is None:
            return
        self.stats[rec["used"]] = self.stats.get(rec["used"], 0) + 1
        with self.store.tx():
            self.store.conn.execute(
                "INSERT OR REPLACE INTO team_log(lead_key,at,day,lead_id,business,website,email,mailbox,msgid,fit,"
                "fit_why,fact,quote,page,opening,writer,used,why) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (lead.key, now, day, lead.lead_id, lead.business, lead.website, email, mailbox, msgid, rec["fit"],
                 rec["fit_why"], rec["fact"], rec["quote"], rec["page"],
                 _join(rec, "").strip() if rec["used"] == "team" else "", rec["writer"], rec["used"], rec["why"]))


def _join(rec: dict, intro: str) -> str:
    """The new opening: the team's sentence alone, or in front of the sentence the offer depends on."""
    return f"{rec['opening']} {intro}" if rec.get("keep_intro") else rec["opening"]


# ---------------------------------------------------------------------- the Sheet's "Agent Team" tab
def sheet_rows(store, tz: str, fmt_local, limit: int = 3000, leads: dict | None = None) -> list[list]:
    """One row per business the team looked at: e-mailed ones (team_log) and the ones the qualifier skipped, newest
    first, with what happened after: sent, bounced, replied."""
    conn = store.conn

    def has(name):
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()

    rows = []
    if has("team_log"):
        for r in conn.execute("SELECT * FROM team_log ORDER BY at DESC LIMIT ?", (limit,)).fetchall():
            rows.append((r["at"], [fmt_local(tz, r["at"]), r["lead_id"] or "", r["business"] or "", r["website"] or "",
                                   r["fit"] or "keep", r["fit_why"] or "", r["fact"] or "", r["quote"] or "",
                                   r["page"] or "", r["opening"] or "", r["used"] or "", r["why"] or "",
                                   _status(conn, r["lead_key"], r["email"]), r["mailbox"] or "", r["lead_key"]]))
    if has("qualified"):
        for r in conn.execute("SELECT * FROM qualified WHERE keep=0 ORDER BY at DESC LIMIT ?", (limit,)).fetchall():
            ld = (leads or {}).get(r["lead_key"])
            rows.append((r["at"], [fmt_local(tz, r["at"]), getattr(ld, "lead_id", "") or "",
                                   getattr(ld, "business", "") or "", getattr(ld, "website", "") or "", "skip",
                                   r["why"] or "", "", "", "", "",
                                   "no e-mail", "the qualifier skipped it (chain, franchise or larger firm)", "",
                                   "", r["lead_key"]]))
    rows.sort(key=lambda x: -(x[0] or 0))
    return [r for _, r in rows[:limit]]


def _status(conn, lead_key: str, email: str) -> str:
    """sent / bounced / replied (kind) / opted out / no reply, from the robot's own memory."""
    s = [x[0] for x in conn.execute("SELECT status FROM sends WHERE lead_key=? AND email=? ORDER BY sent_at",
                                    (lead_key, email)).fetchall()]
    t = conn.execute("SELECT stage, reply_kind, step FROM threads WHERE email=?", (email,)).fetchone()
    if t is not None:
        if t["reply_kind"]:
            return f"replied ({t['reply_kind']})"
        if t["stage"] in ("bounced", "opted_out", "no_reply", "replied"):
            return t["stage"].replace("_", " ")
        if t["stage"] == "active":
            return f"sent ({t['step']} e-mail{'s' if (t['step'] or 0) != 1 else ''})"
    if "invalid" in s:
        return "bounced"
    return s[-1] if s else ""

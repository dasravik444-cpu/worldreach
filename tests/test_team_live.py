"""The agent team on LIVE first e-mails (owner, 23 Dec 2026): only the opening can change, the checker gates it, and
anything short of a pass sends the standard e-mail."""
from __future__ import annotations

from outreach_helpers import Clock, FakeMailbox, box, make_leads, outreach_config
from test_engine import run_day

from worldreach.outreach import templates as T
from worldreach.outreach.store import Store
from worldreach.team import agents as A
from worldreach.team import live as L

OPENING = "I noticed your website says the gym has been run by the same family since 1987."


def fake_agents(monkeypatch, *, ok=lambda lead: True, calls=None):
    def research(lead):
        if calls is not None:
            calls.append(lead.business)
        return {"fact": "family-run since 1987", "quote": "Family-run since 1987.", "url": lead.website + "/about",
                "_pages": []}
    monkeypatch.setattr(A, "research", research)
    monkeypatch.setattr(A, "write", lambda lead, fact, intro: {"opening": OPENING, "by": "qwen3:4b", "why": ""})
    monkeypatch.setattr(A, "check", lambda lead, fact, op, body, footer, lint_fn:
                        {"ok": ok(lead), "problems": [] if ok(lead) else ["words not backed by their sentence: x"]})


def bodies(mb):
    return {str(m["To"]): m.get_body(("plain",)).get_content() for _, m in mb.sent if str(m["To"]) != "owner@example.org"}


def test_team_opening_goes_out_only_when_checked_and_the_rest_stays_word_for_word(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    fake_agents(monkeypatch, ok=lambda lead: lead.business != "Iron Temple 2")
    o = outreach_config(email={"attachment": "", "attach_follow_ups": False, "team": True},
                        ramp={"gmail": [3], "max_24h": {"gmail": 3}})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=leads, o=o, live=True)
    got = bodies(mb)
    assert len(got) == 3
    for lead in leads:
        body = got[lead.emails[0]]
        intro = T.context(lead, o, mailbox_name="")["intro"]
        if lead.business == "Iron Temple 2":
            assert OPENING not in body and intro in body               # failed the check: the standard e-mail
        else:
            assert OPENING in body and intro not in body
            # everything but the opening is the standard e-mail, word for word
            std = T.first_email(lead, o, mailbox_name="")[1]
            assert body.strip() == std.replace(intro, OPENING, 1).strip()
    log = {r["business"]: r for r in store.q("SELECT * FROM team_log")}
    assert log["Iron Temple 1"]["used"] == "team" and log["Iron Temple 1"]["opening"] == OPENING
    assert log["Iron Temple 2"]["used"] == "standard" and log["Iron Temple 2"]["why"].startswith("checker:")
    assert log["Iron Temple 2"]["opening"] == "" and log["Iron Temple 1"]["fact"] == "family-run since 1987"
    rows = L.sheet_rows(store, "America/Chicago", lambda tz, t: str(t))
    assert len(rows) == 3 and {r[10] for r in rows} == {"team", "standard"} and all(r[12].startswith("sent") for r in rows)


def test_team_off_or_dry_run_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    calls = []
    fake_agents(monkeypatch, calls=calls)
    o = outreach_config(email={"attachment": "", "attach_follow_ups": False, "team": False},
                        ramp={"gmail": [2], "max_24h": {"gmail": 2}})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=make_leads(2), o=o, live=True)
    assert len(bodies(mb)) == 2 and all(OPENING not in b for b in bodies(mb).values()) and calls == []


def test_the_sentence_behind_the_offer_stays_after_the_team_sentence_and_errors_send_the_standard(tmp_path, monkeypatch):
    store = Store(str(tmp_path / "o.sqlite"))
    o = outreach_config(email={"attachment": "", "team": True})
    lead = make_leads(1)[0]
    monkeypatch.setattr(T, "offer_for", lambda lead, o: "receptionist")
    fake_agents(monkeypatch)
    team = L.LiveTeam(store, o)
    std = T.first_email(lead, o, mailbox_name="Ravi")[1]
    intro = T.context(lead, o, mailbox_name="Ravi")["intro"]
    assert "online" in intro and "website" in intro      # the sentence the receptionist offer depends on
    s, b = team.first_email(lead, o, "Ravi")
    assert b == std.replace(intro, OPENING + " " + intro, 1)
    monkeypatch.undo()
    monkeypatch.setattr(A, "research", lambda lead: (_ for _ in ()).throw(RuntimeError("model down")))
    team2 = L.LiveTeam(store, o)
    s, b = team2.first_email(lead, o, "Ravi")
    assert b == T.first_email(lead, o, mailbox_name="Ravi")[1]
    assert team2.pending[lead.key]["why"].startswith("team error") and team2.pending[lead.key]["used"] == "standard"


def test_the_time_budget_per_run_holds(tmp_path, monkeypatch):
    calls = []
    fake_agents(monkeypatch, calls=calls)
    store = Store(str(tmp_path / "o.sqlite"))
    o = outreach_config(email={"attachment": "", "team": True})
    now = [0.0]
    team = L.LiveTeam(store, o, clock=lambda: now[0], max_per_run=2)
    for lead in make_leads(4):
        team.first_email(lead, o, "Ravi")
        now[0] += 10
    assert len(calls) == 2
    assert [r["why"] for r in team.pending.values()][2:] == ["team time for this run used up"] * 2


def test_only_warnings_the_team_sentence_adds_can_stop_it(tmp_path, monkeypatch):
    """A lint warning the standard e-mail has too (its subject's length) goes out either way (25 Dec 2026)."""
    seen = []

    def check(lead, fact, op, body, footer, lint_fn):
        got = lint_fn(body)
        seen.append(got)
        return {"ok": not got, "problems": got}

    fake_agents(monkeypatch)
    monkeypatch.setattr(A, "check", check)

    def lint(subject, body, footer=""):
        out = ["the subject has 62 characters: keep it under 60"]
        if "BLACKBARN" in body:
            out.append("words in capitals: BLACKBARN")
        return out

    store = Store(str(tmp_path / "o.sqlite"))
    o = outreach_config(email={"attachment": "", "attach_follow_ups": False, "team": True})
    lead = make_leads(1)[0]
    subject, body = T.first_email(lead, o, mailbox_name="")
    team = L.LiveTeam(store, o, lint_fn=lint)
    assert team.first_email(lead, o, "")[1] != body                  # the subject's length no longer stops it
    assert seen[-1] == []
    monkeypatch.setattr(A, "write", lambda lead, fact, intro: {"opening": "BLACKBARN has run since 1987.", "by": "q"})
    team2 = L.LiveTeam(store, o, lint_fn=lint)
    lead2 = make_leads(2)[1]
    assert team2.first_email(lead2, o, "")[1] == T.first_email(lead2, o, mailbox_name="")[1]
    assert seen[-1] == ["words in capitals: BLACKBARN"]                 # what the team adds still stops it

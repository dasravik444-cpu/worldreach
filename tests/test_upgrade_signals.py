"""17 Dec 2026 upgrade: new kinds of business, website signals, the offer each business gets, the careful sending
plan, more mailboxes, replies per offer. Offline, nothing is sent."""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from outreach_helpers import Clock, outreach_config

from leadgen.enrich.extract import (SIGNAL_BOOKING, SIGNAL_CHAT, SIGNAL_REVIEWS, ad_signals, tool_signals)
from worldreach import settings as S
from worldreach.mail.lint import lint
from worldreach.outreach import config as C
from worldreach.outreach import templates as T
from worldreach.outreach.leads import Lead
from worldreach.outreach.store import Store
from worldreach.outreach.summary import reply_rate_by_offer

ROOT = Path(__file__).resolve().parent.parent
NEW_KINDS = ["legal", "accounting", "insurance_finance", "agency", "recruitment", "property", "design_build"]


def lead(category="legal", signals="", website="https://smithlaw.com", email="anna@smithlaw.com", country="US",
         person="Anna Smith", **kw) -> Lead:
    return Lead(key=f"k-{category}-{signals[:8]}-{website[-6:]}-{country}", lead_id="AUS-1", business="Smith & Co",
                category_key=category, emails=[email], website=website, signals=signals, country=country,
                market=country.lower(), city="Austin", person=person, email_sources="website", **kw)


# ------------------------------------------------------------------------------------------- the lead finder
def test_new_kinds_are_in_the_shared_categories():
    cats = tomllib.loads((ROOT / "config/shared/categories.toml").read_text())["categories"]
    keys = [c["key"] for c in cats]
    assert len(keys) == len(set(keys))
    for k in NEW_KINDS:
        c = next(c for c in cats if c["key"] == k)
        assert c["overture"] and c["osm"] and c["label"]


@pytest.mark.parametrize("code", ["us", "gb", "ie", "ca"])
def test_every_market_loads_the_new_kinds_and_skips_big_firms(code):
    m = C.load_market(code)
    keys = {c["key"] for c in m.categories}
    assert set(NEW_KINDS) <= keys
    assert "deloitte" in m.chains and "robert half" in m.chains


def test_tool_signals():
    assert tool_signals('<script src="https://assets.calendly.com/x.js"></script>') == [SIGNAL_BOOKING]
    assert tool_signals('<a href="https://wa.me/15551234567">WhatsApp</a>') == [SIGNAL_CHAT]
    assert tool_signals('<script src="//embed.tawk.to/abc/default"></script>') == [SIGNAL_CHAT]
    assert tool_signals('<div class="birdeye"><script src="https://birdeye.com/embed.js"></script></div>') == \
        [SIGNAL_REVIEWS]
    assert tool_signals('<a class="btn" href="/appointments">Book an appointment</a>') == [SIGNAL_BOOKING]
    assert tool_signals("<p>Call us on 555 0100 for a quote.</p>") == []
    # the old ad signals are unchanged, and the new labels never read as "objects to advertising"
    assert ad_signals("<script>fbq('init', '123');</script>") == ["Runs Meta (Facebook/Instagram) ads"]
    assert not any("advertising" in x.lower() for x in (SIGNAL_BOOKING, SIGNAL_CHAT, SIGNAL_REVIEWS))


# ------------------------------------------------------------------------------------------------ the offer
def test_kinds_map_to_their_own_words():
    assert T.category_group("accounting") == "accounting"        # not "auto" (acc-OUNT-ing has no "car", but check)
    assert T.category_group("insurance_finance") == "finance"
    assert T.category_group("design_build") == "design"
    assert T.category_group("gym") == "fitness" and T.category_group("home_services") == "home"


def test_offer_follows_the_website():
    o = outreach_config()
    assert T.offer_for(lead("home_services", "No online booking seen on website\nNo chat seen on website"), o) \
        == "receptionist"
    assert T.offer_for(lead("salon", "No online booking seen on website"), o) == ""        # salons: win-back
    assert T.offer_for(lead("gym", "Runs Google Ads\nNo chat seen on website"), o) == "speed"
    assert T.offer_for(lead("gym", "Runs Google Ads\nLive chat on website"), o) == ""
    assert T.offer_for(lead("auto", website="", email="joesgarage@gmail.com"), o) == "website"
    assert T.offer_for(lead("auto", website="", email="joe@joesgarage.com"), o) == ""    # has a domain: a site exists
    off = outreach_config(email={**C.DEFAULTS["email"], "signal_offers": False})
    assert T.offer_for(lead("home_services", "No online booking seen on website"), off) == ""


def test_the_first_line_says_only_what_was_seen():
    o = outreach_config()
    _, body = T.first_email(lead("home_services", "No online booking seen on website"), o)
    assert "book online" in body or "online booking" in body
    _, body = T.first_email(lead("home_services", ""), o)
    assert "book online" not in body and "online booking" not in body
    for kind in NEW_KINDS + ["gym", "salon", "home_services"]:      # no signal: no claim about the website
        _, body = T.first_email(lead(kind, ""), o)
        assert "website" not in body.split("\n\n")[1] and "ads" not in body.split("\n\n")[1], body
    _, body = T.first_email(lead("auto", website="", email="joesgarage@gmail.com"), o)
    assert "couldn't find a website" in body


CASES = [(k, s, w, e) for k in NEW_KINDS + ["gym", "salon", "home_services", "realestate", "restaurant"]
         for s, w, e in [("", "https://x.com", "anna@x.com"),
                         ("No online booking seen on website\nNo chat seen on website", "https://x.com", "anna@x.com"),
                         ("Runs Google Ads\nNo chat seen on website", "https://x.com", "anna@x.com"),
                         ("", "", "anna.x@gmail.com")]]


@pytest.mark.parametrize("country", ["US", "GB", "IE", "CA"])
@pytest.mark.parametrize("kind,signals,website,email", CASES)
def test_every_new_email_passes_the_text_check(country, kind, signals, website, email):
    o = outreach_config()
    for person in ("Anna Smith", ""):
        ld = lead(kind, signals, website=website, email=email, country=country, person=person)
        ctx = T.context(ld, o)
        subject, body = T.first_email(ld, o)
        assert not lint(subject, body, footer=ctx["footer"]), (kind, signals, lint(subject, body, footer=ctx["footer"]))
        assert "{" not in body and "{" not in subject
        for n in (1, 2):
            fu = T.follow_up(ld, o, n)
            assert not lint("Re: " + subject, fu, footer=ctx["footer"], follow_up=True)
            assert "{" not in fu


# ------------------------------------------------------------------------------------- volume and mailboxes
def test_safe_plan_is_a_setting_and_off_by_default(tmp_path):
    path = ROOT / "config" / "outreach.toml"
    normal = C.load(path, settings={"SENDER_NAME": "Ravik"})
    assert normal["plan"] == "normal" and normal["ramp"]["gmail"][-1] == 100
    safe = C.load(path, settings={"SENDER_NAME": "Ravik", "SENDING_PLAN": "safe"})
    assert safe["plan"] == "safe"
    assert safe["ramp"]["gmail"] == [10, 15, 20, 25, 30, 35] and safe["ramp"]["max_24h"]["gmail"] == 40
    assert safe["ramp"]["outlook"][-1] <= 25 and safe["ramp"]["max_24h"]["outlook"] == 30


def test_ten_mailboxes_from_settings_alone():
    st = {}
    for i in range(1, 11):
        st[f"MAILBOX_{i}"] = "outlook" if i == 10 else "gmail"
        st[f"MAILBOX_{i}_ADDRESS"] = f"box{i}@{'outlook' if i == 10 else 'gmail'}.com"
        st[f"MAILBOX_{i}_PASSWORD"] = "abcd efgh ijkl mnop"
    st["OUTLOOK_CLIENT_ID"] = "00000000-0000-0000-0000-000000000000"
    boxes = S.mailboxes(st)
    assert len(boxes) == 10 and boxes[-1].kind == "outlook" and not any(b.problem() for b in boxes)


# ------------------------------------------------------------------------------------------ replies per offer
def test_replies_are_counted_per_offer(tmp_path):
    db = tmp_path / "outreach.db"
    st = Store(str(db))
    st.conn.execute("ALTER TABLE threads DROP COLUMN offer")         # a store from before the upgrade
    st.conn.close()
    st = Store(str(db))                                                # opening it again adds the column back
    now = Clock().now()
    for i, offer in enumerate(["receptionist", "receptionist", "retention", None]):
        st.conn.execute("INSERT INTO threads(email,lead_key,stage,step,first_sent,updated_at,offer) "
                        "VALUES(?,?,?,?,?,?,?)", (f"a{i}@x{i}.com", f"k{i}", "active", 1, now - 3600, now, offer))
    st.conn.execute("INSERT INTO replies(email,lead_key,kind,received_at) VALUES('a0@x0.com','k0','positive',?)", (now,))
    rows = {name: (r, w) for name, r, w in reply_rate_by_offer(st, now)}
    assert rows["receptionist"] == (1, 2) and rows["retention"] == (0, 1) and rows["earlier e-mails"] == (0, 1)


def test_wr_set_takes_the_new_settings(tmp_path, monkeypatch, capsys):
    import argparse

    from worldreach import cli

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    (tmp_path / "settings.txt").write_text("SENDER_NAME=Ravik\n")
    assert cli.cmd_set(argparse.Namespace(key="SENDING_PLAN", value=["safe"])) == 0
    assert cli.cmd_set(argparse.Namespace(key="SENDING_PLAN", value=["turbo"])) == 2
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_9", value=["gmail"])) == 0
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_10_ADDRESS", value=["Box10@Outlook.com"])) == 0
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_3_MAX_PER_DAY", value=["25"])) == 0
    assert cli.cmd_set(argparse.Namespace(key="MAILBOX_11", value=["gmail"])) == 2
    text = (tmp_path / "settings.txt").read_text()
    assert "SENDING_PLAN=safe" in text and "MAILBOX_10_ADDRESS=box10@outlook.com" in text and "MAILBOX_3_MAX_PER_DAY=25" in text


def test_laptop_searches_longer(monkeypatch):
    from worldreach import robot

    job = robot.JOBS["leads"]
    monkeypatch.delenv("ROBOT_HOST", raising=False)
    assert robot.command(job, {})[-3:] == ["140", "--hunt-minutes", "30"]
    monkeypatch.setenv("ROBOT_HOST", "laptop")
    # longer than the tablet, and the search plus its e-mail hunt inside the job's 200 minutes (20 Dec 2026)
    assert robot.command(job, {})[-3:] == ["160", "--hunt-minutes", "30"]
    assert robot.command(job, {"ROBOT_LEAD_MINUTES": "90"})[-3] == "90"

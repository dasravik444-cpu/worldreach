"""Aurenflow International 1, 2 and 3 (owner, 19 Dec 2026): one code, three folders, three territories, no business
written to by two robots, a stats file for the owner's widget, and the switch that turns cg/cgw into wr2/wr3."""
from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from outreach_helpers import Clock, FakeMailbox, box, engine, make_leads

from worldreach import instance as I
from worldreach.outreach import config as C
from worldreach.outreach import peers as P
from worldreach.outreach import stats
from worldreach.outreach.store import Store

ROOT = Path(__file__).resolve().parent.parent


def _intl():
    spec = importlib.util.spec_from_file_location("intl", ROOT / "laptop" / "intl.py")
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["intl"] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------------------- who am I
def test_the_folder_name_says_which_robot_and_its_own_tabs_carry_a_suffix_except_do_not_contact():
    assert I.robot_id({}, Path("/home/x/robots/worldreach")) == "wr"
    assert I.robot_id({}, Path("/home/x/robots/worldreach-2")) == "wr2"
    assert I.robot_id({}, Path("/home/x/robots/worldreach-3")) == "wr3"
    assert I.robot_id({"ROBOT_ID": "WR3"}, Path("/x/worldreach")) == "wr3"
    o = C.load(settings={"ROBOT_ID": "wr2", "TERRITORY": "uk-ireland"})
    assert o["robot"] == {"id": "wr2", "label": "Aurenflow International 2"}
    assert o["tabs"]["outreach"] == "Outreach (Intl 2)" and o["tabs"]["replies"] == "Replies (Intl 2)"
    assert o["tabs"]["dnc"] == "Do Not Contact"                  # one list, shared by every robot
    assert o["territory"] == ["gb", "ie"]
    plain = C.load(settings={"ROBOT_ID": "wr"})                  # the first robot keeps its tabs as they are
    assert plain["tabs"]["outreach"] == "Outreach" and plain["territory"] is None


def test_territories_are_the_owners_split_and_searched_in_his_order():
    t = I.load_territories(ROOT)
    east, west = t["us-east"], t["us-west"]
    assert east[:3] == ["us/new-york", "us/boston", "us/philadelphia"] and len(east) == 12
    assert not set(east) & set(west)
    from worldreach.cli import city_order

    us = {c for m, c in city_order(["us"])}
    assert {x.split("/")[1] for x in east + west} == us          # every US city belongs to exactly one robot
    for slug in (x.split("/")[1] for x in east):                 # the East is the Eastern time zone
        tz = C.load_market("us").cities
        assert any(v[1].startswith(("America/New_York", "America/Indiana")) for k, v in tz.items()
                   if C.load_market("us").slugs[k] == slug)
    order = I.cities_in(city_order(["us", "gb", "ie"]), I.territory({"TERRITORY": "us-west"}, ROOT))
    assert order[:2] == [("us", "austin"), ("us", "nashville")]
    assert I.cities_in(city_order(["gb", "ie"]), ["gb", "ie"])[0] == ("gb", "manchester")
    with pytest.raises(ValueError):
        I.territory({"TERRITORY": "mars"}, ROOT)
    assert I.territory({"TERRITORY": "us/austin, gb"}, ROOT) == ["us/austin", "gb"]


def test_canada_australia_and_new_zealand_are_in_no_territory():
    for cities in I.load_territories(ROOT).values():
        assert not any(c.split("/")[0] in ("ca", "au", "nz") for c in cities)


# ---------------------------------------------------------------------------------------------------- territory
def _o(territory):
    from outreach_helpers import outreach_config

    o = outreach_config()
    o["territory"] = territory
    o["robot"] = {"id": "wr", "label": "Aurenflow International 1"}
    return o


def test_first_emails_only_in_its_cities_but_follow_ups_go_on_everywhere(tmp_path):
    clock = Clock("2026-11-10 10:00", "America/New_York")
    store = Store(str(tmp_path / "outreach.sqlite"))
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    austin = make_leads(3, prefix="AUS")
    nyc = make_leads(3, prefix="NYC", tz="America/New_York", city="New York", start=10)
    # before the split: the robot wrote to Austin
    engine(store, clock, [box(1)], {mb.address: mb}, leads=austin, o=_o(None), max_emails=3).run()
    assert len(mb.to()) == 3
    # after the split (TERRITORY=us-east): new first e-mails only to New York; Austin's follow-ups still go out
    clock.set("2026-11-16 10:00", "America/New_York")
    more_austin = make_leads(3, prefix="AUS", start=20)
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=austin + more_austin + nyc, o=_o(["us/new-york"]),
                 max_emails=20)
    eng.run()
    sent = mb.to()[3:]
    assert {a for a in sent if "nycbiz" in a} == {f"owner{i}@nycbiz{i}.com" for i in (10, 11, 12)}
    assert not {f"owner{i}@ausbiz{i}.com" for i in (20, 21, 22)} & set(sent)   # new Austin businesses: wr3's now
    assert sum("ausbiz" in a for a in sent) == 3                 # the follow-ups of the old Austin conversations
    assert not eng._mine(more_austin[0]) and eng._mine(nyc[0])


# ---------------------------------------------------------------------------------------------------- peers
def _peer(tmp_path: Path, name: str) -> Path:
    folder = tmp_path / name
    (folder / "data").mkdir(parents=True)
    s = Store(str(folder / "data" / "outreach.sqlite"))
    s.conn.execute("INSERT INTO threads(email, lead_key, domain, stage, updated_at) VALUES(?,?,?,?,1)",
                   ("owner1@ausbiz1.com", "k-AUS-1", "ausbiz1.com", "active"))
    s.conn.execute("INSERT INTO threads(email, lead_key, domain, stage, updated_at) VALUES(?,?,?,?,1)",
                   ("someone@ausbiz3.com", "k-OTHER", "ausbiz3.com", "active"))
    s.suppress("owner2@ausbiz2.com", "email", "opted out", "reply")
    s.conn.commit()
    s.close()
    return folder


def test_no_business_gets_a_first_email_another_robot_wrote_to_or_was_told_no(tmp_path):
    me = tmp_path / "worldreach-3"
    me.mkdir()
    _peer(tmp_path, "worldreach")
    (tmp_path / "plant-parlour").mkdir()                         # not a robot of ours: never read
    peers = P.load({}, me)
    assert peers.read == ["worldreach"]
    clock = Clock()
    store = Store(str(tmp_path / "mine.sqlite"))
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=make_leads(5), o=_o(None), max_emails=10, peers=peers)
    eng.run()
    got = set(mb.to())
    assert "owner1@ausbiz1.com" not in got                       # same business, written to by wr
    assert "owner2@ausbiz2.com" not in got                       # opted out at wr
    assert "owner3@ausbiz3.com" not in got                       # wr writes to that company already
    assert {"owner4@ausbiz4.com", "owner5@ausbiz5.com"} <= got
    assert eng.stats["other_robot"] == 1
    assert P.folders({"PEERS": "none"}, me) == []


def test_a_broken_peer_memory_is_said_not_fatal(tmp_path):
    me = tmp_path / "worldreach-2"
    me.mkdir()
    (tmp_path / "worldreach" / "data").mkdir(parents=True)
    (tmp_path / "worldreach" / "data" / "outreach.sqlite").write_bytes(b"not a database at all" * 50)
    peers = P.load({}, me)
    assert peers.problems and not peers.read


# ---------------------------------------------------------------------------------------------------- stats
def test_stats_file_counts_sent_replies_and_clients_closed(tmp_path):
    clock = Clock()
    store = Store(str(tmp_path / "outreach.sqlite"))
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    leads = make_leads(4)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, o=_o(None), max_emails=4).run()
    # a mailbox's history carried from a clinic robot: not this robot's e-mails
    store.conn.execute("INSERT INTO sends(email, lead_key, mailbox, step, sent_at, day, status) "
                       "VALUES('x@clinic.com','k-x','sender1@gmail.com',1,?,'2026-11-10','sent')", (clock.now(),))
    store.conn.execute("INSERT INTO replies(email, lead_key, mailbox, kind, received_at) VALUES(?,?,?,?,?)",
                       ("owner1@ausbiz1.com", "k-AUS-1", "sender1@gmail.com", "positive", clock.now()))
    store.conn.execute("INSERT INTO replies(email, lead_key, mailbox, kind, received_at) VALUES(?,?,?,?,?)",
                       ("owner2@ausbiz2.com", "k-AUS-2", "sender1@gmail.com", "auto", clock.now()))
    leads[0].status = "Customer - signed 19 Dec"
    leads[1].status = "Called"
    assert stats.note_closed(store, leads, clock.now()) == 1
    assert stats.note_closed(store, leads, clock.now() + 99) == 0            # noted once
    o = _o(None)
    path = stats.write(store, o, clock.now() + 60, tmp_path / "stats.json")
    d = json.loads(path.read_text())
    assert d["robot"] == "wr" and d["sent"] == {"24h": 4, "total": 4} and d["businesses"]["total"] == 4
    assert d["replies"] == {"24h": 1, "total": 1} and d["interested"]["total"] == 1
    assert d["clients_closed"] == {"24h": 1, "total": 1}
    d2 = stats.numbers(store, clock.now() + 3 * 86400)
    assert d2["clients_closed"] == {"24h": 0, "total": 1} and d2["sent"]["24h"] == 0


# ---------------------------------------------------------------------------------------------------- the switch
def test_switch_settings_take_the_clinic_mailboxes_and_the_shared_sheet_but_no_clinic_rules():
    intl = _intl()
    clinic = [("WR_SHEET_ID", "clinic-sheet"), ("SENDER_NAME", "Ravik"), ("MAILBOX_1", "gmail"),
              ("MAILBOX_1_ADDRESS", "a@gmail.com"), ("MAILBOX_1_PASSWORD", "p"), ("MAILBOX_2_MAX_PER_DAY", "20"),
              ("MARKETS", "in"), ("ROBOT", "intl"), ("ATTACH_PDF", "yes"), ("HEALTHCHECK_URL", "https://hc-ping.com/x"),
              ("LIVE", "yes")]
    wr = [("WR_SHEET_ID", "wr-sheet"), ("MARKETS", "us,gb,ie")]
    text, left = intl.new_settings(intl.NEW[0], clinic, wr)
    d = dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))
    assert d["WR_SHEET_ID"] == "wr-sheet" and d["ROBOT_ID"] == "wr2" and d["MARKETS"] == "gb,ie"
    assert d["TERRITORY"] == "uk-ireland" and d["MAILBOX_1_ADDRESS"] == "a@gmail.com"
    assert d["MAILBOX_2_MAX_PER_DAY"] == "20"                    # the owner's limits stay as they were
    assert d["HEARTBEAT_URL"] == "https://hc-ping.com/x" and d["LIVE"] == "yes"
    assert left == ["ATTACH_PDF", "MARKETS", "ROBOT"]


def test_switch_carries_each_mailboxs_warm_up_but_not_the_clinic_conversations(tmp_path):
    intl = _intl()
    clinic = Store(str(tmp_path / "clinic.sqlite"))
    clinic.set_box("a@gmail.com", step=6, cap=350, cap_day="2026-12-19", paused_until=5.0)
    clinic.set_box("other@gmail.com", step=2)
    for i in range(3):
        clinic.conn.execute("INSERT INTO sends(email, lead_key, mailbox, step, sent_at, day, status) VALUES(?,?,?,?,?,?,?)",
                            (f"c{i}@clinic.com", f"k{i}", "a@gmail.com", 1, 100.0 + i, "2026-12-19", "sent"))
    clinic.conn.execute("INSERT INTO threads(email, lead_key, stage, updated_at) VALUES('c0@clinic.com','k0','active',1)")
    clinic.event("a@gmail.com", "limit", "daily limit")
    clinic.conn.commit()
    clinic.close()
    dest = tmp_path / "new.sqlite"
    assert intl.carry_mailboxes(tmp_path / "clinic.sqlite", dest, ["A@gmail.com"], Store) == {"a@gmail.com": 3}
    assert intl.carry_mailboxes(tmp_path / "clinic.sqlite", dest, ["a@gmail.com"], Store) == {"a@gmail.com": 0}
    s = Store(str(dest))
    assert s.box("a@gmail.com")["step"] == 6 and s.box("a@gmail.com")["cap"] == 350
    assert s.box("other@gmail.com") == {}
    assert s.scalar("SELECT COUNT(*) FROM sends", (), 0) == 3
    assert s.scalar("SELECT COUNT(*) FROM threads", (), 0) == 0          # no clinic conversation comes along
    assert s.scalar("SELECT COUNT(*) FROM events", (), 0) == 1
    assert stats.numbers(s)["sent"]["total"] == 0                         # and none counts as this robot's e-mail


def test_switch_takes_the_lead_databases_of_the_territory_only(tmp_path):
    intl = _intl()
    for name in ("gb-manchester", "ie-dublin", "us-austin", "us-nashville", "us-new-york", "outreach"):
        sqlite3.connect(tmp_path / f"{name}.sqlite").close()
    assert [p.stem for p in intl.lead_dbs(tmp_path, ["gb", "ie"])] == ["gb-manchester", "ie-dublin"]
    west = I.load_territories(ROOT)["us-west"]
    assert [p.stem for p in intl.lead_dbs(tmp_path, west)] == ["us-austin", "us-nashville"]
    f = tmp_path / "settings.txt"
    f.write_text("MARKETS=us,gb,ie\nLIVE=yes\n")
    assert intl.set_setting(f, "TERRITORY", "us-east") and not intl.set_setting(f, "TERRITORY", "us-east")
    assert f.read_text().splitlines() == ["MARKETS=us,gb,ie", "LIVE=yes", "TERRITORY=us-east"]


def test_clinic_replies_in_a_taken_over_mailbox_still_reach_the_owner_and_get_nothing_back(tmp_path):
    """Owner, 19 Dec 2026 ("switch now, stop clinics"): the clinic conversations get no more e-mails, but a clinic
    that answers one of the mailboxes wr2/wr3 took over still reaches the owner, and a "no" goes on Do Not Contact."""
    from worldreach.mail.base import InboxEvent, body_text

    me = tmp_path / "worldreach-2"
    me.mkdir()
    clinic = tmp_path / "clinicgrowth"
    (clinic / "data").mkdir(parents=True)
    s = Store(str(clinic / "data" / "outreach.sqlite"))
    for email, name in (("dr.rao@smileclinic.co.uk", "Smile Dental"), ("info@skinlab.co.uk", "Skin Lab"),
                        ("gone@oldclinic.co.uk", "Old Clinic")):
        s.conn.execute("INSERT INTO threads(email, lead_key, business, domain, stage, msgids, updated_at) "
                       "VALUES(?,?,?,?,?,?,1)", (email, "k-" + name, name, email.split("@")[1], "active",
                                                 json.dumps([f"<{name.replace(' ', '')}@mail>"])))
    s.conn.commit()
    s.close()
    peers = P.load({}, me)
    assert "dr.rao@smileclinic.co.uk" in peers.handover and peers.handover_msgids["<SmileDental@mail>"]
    clock = Clock()
    store = Store(str(tmp_path / "mine.sqlite"))                 # wr2's own memory: nothing written yet
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    mb.inbox += [InboxEvent("reply", "dr.rao@smileclinic.co.uk", "positive", "Yes, send me the details please."),
                 InboxEvent("reply", "info@skinlab.co.uk", "negative", "Please remove us."),
                 InboxEvent("reply", "gone@oldclinic.co.uk", "auto", "Out of office")]
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=[], o=_o(None), max_emails=0, peers=peers)
    eng.run()
    assert mb.scans == 1                                         # read although this robot never wrote to anyone
    to = mb.to()
    assert not {"dr.rao@smileclinic.co.uk", "info@skinlab.co.uk", "gone@oldclinic.co.uk"} & set(to)  # nothing back
    alert = [m for _, m in mb.sent if str(m["To"]) == "owner@example.org"]
    assert len(alert) == 1
    text = body_text(alert[0])
    assert "Smile Dental (dr.rao@smileclinic.co.uk)" in text and "Yes, send me the details" in text
    assert "old clinic robot (clinicgrowth)" in text and "Skin Lab" not in text and "Old Clinic" not in text
    assert "info@skinlab.co.uk" in store.suppressed_values()
    assert not store.one("SELECT 1 FROM threads")                # no conversation started with any clinic

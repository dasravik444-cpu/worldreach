"""The sending engine: warm-up, turns between mailboxes, follow-ups, replies, bounces, brakes, country rules."""
from __future__ import annotations

from outreach_helpers import (Clock, FakeMailbox, box, engine, lead_row, make_leads, outreach_config, sheet,
                              status_of, tab)

from worldreach.mail.base import InboxEvent, body_text
from worldreach.outreach import ramp
from worldreach.outreach.store import Store
from worldreach.settings import MailboxConfig


def run_day(store, clock, boxes, mailers, day: str, *, leads=None, client=None, hours=range(8, 21), tz="America/Chicago",
            **kw):
    """One sending day: a run at half past every hour (like the robot)."""
    out = []
    for h in hours:
        clock.set(f"{day} {h:02d}:35", tz)
        eng = engine(store, clock, boxes, mailers, leads=leads, client=client, **kw)
        out.append(eng.run())
    return out


def test_dry_run_prepares_and_checks_the_emails_and_sends_nothing(tmp_path):
    client, session = sheet({"Leads US": [lead_row(i) for i in range(1, 6)]})
    clock = Clock("2026-11-10 10:00")
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    code, summary = engine(store, clock, [box(1)], {"sender1@gmail.com": mb}, client=client, live=False).run()
    assert code == 0 and summary["planned"] == 5 and mb.sent == []
    rows = tab(session, "Email Preview")
    assert len(rows) == 5 and all(r["Text Check"] == "OK" for r in rows), [r["Text Check"] for r in rows]
    assert "Iron Temple 1" in rows[0]["Body"] and "12 Park Street" in rows[0]["Body"]
    assert status_of(session, "Leads US", "AUS-1") == ""
    assert store.box("sender1@gmail.com").get("cap_day") is None      # a look does not start the warm-up


def test_first_day_sends_fifty_spread_over_the_office_hours(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(400)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-10", leads=leads)
    assert len(mb.sent) == 50
    hours = sorted({int((t - mb.sent[0][0]) // 3600) for t, _ in mb.sent})
    assert len(hours) >= 6                              # not all at once
    gaps = [b[0] - a[0] for a, b in zip(mb.sent, mb.sent[1:])]
    assert min(gaps) >= 45                              # never closer than the smallest gap
    assert len(set(mb.to())) == 50                      # nobody twice


def test_warm_up_follows_the_plan_50_100_200_and_stops_at_the_24_hour_guard(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(6000)
    o = outreach_config(email={"follow_up_days": []})
    per_day = []
    days = ["2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-16", "2026-11-17", "2026-11-18",
            "2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24"]
    for day in days:
        before = len(mb.sent)
        run_day(store, clock, [box(1)], {mb.address: mb}, day, leads=leads, o=o)
        per_day.append(len(mb.sent) - before)
    plan = [50, 100, 200, 250, 300, 350, 400, 450]
    # each day's limit also holds for any 24 hours, so a day can end a few e-mails under its plan
    assert all(0.97 * p <= n <= p for n, p in zip(per_day[:8], plan)), per_day
    assert all(455 <= n <= 480 for n in per_day[8:]), per_day   # the top: Gmail's ceiling is for ANY 24 hours
    times = [t for t, _ in mb.sent]
    import bisect
    assert max(i + 1 - bisect.bisect_right(times, t - 86400) for i, t in enumerate(times)) <= 480


def test_a_day_the_robot_was_off_is_no_day_of_warm_up_and_there_is_never_a_jump(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3000)
    o = outreach_config(email={"follow_up_days": []})
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-10", leads=leads, o=o)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-11", leads=leads, o=o, hours=[9])     # one run only
    sent_day2 = len(mb.sent) - 50
    assert sent_day2 < 50                               # a ninth of the day's 100, far under half
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-12", leads=leads, o=o)
    assert len(mb.sent) - 50 - sent_day2 == 100         # still step 2: yesterday was no full day


def test_two_mailboxes_share_the_leads_and_each_follows_its_own_plan(tmp_path):
    clock = Clock()
    g = FakeMailbox("sender1@gmail.com", clock=clock)
    ol = FakeMailbox("sender2@outlook.com", "outlook", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(500)
    run_day(store, clock, [box(1), box(2, "outlook")], {g.address: g, ol.address: ol}, "2026-11-10", leads=leads)
    assert (len(g.sent), len(ol.sent)) == (50, 20)      # Outlook starts lower
    assert not set(g.to()) & set(ol.to())
    assert str(ol.sent[0][1]["From"]).endswith("<sender2@outlook.com>")


def test_follow_ups_come_from_the_same_mailbox_in_the_same_conversation_and_a_reply_stops_them(tmp_path):
    clock = Clock()
    a, b = FakeMailbox("sender1@gmail.com", clock=clock), FakeMailbox("sender2@gmail.com", clock=clock)
    boxes, mailers = [box(1), box(2)], {a.address: a, b.address: b}
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(6)
    o = outreach_config(email={"follow_up_days": [2, 5]})
    run_day(store, clock, boxes, mailers, "2026-11-10", leads=leads, o=o)
    first = {str(m["To"]): (mb.address, m) for mb in (a, b) for _, m in mb.sent}
    assert len(first) == 6
    # one business answers before the follow-up
    replier = "owner1@ausbiz1.com"
    owner_box = a if first[replier][0] == a.address else b
    owner_box.inbox.append(InboxEvent("reply", replier, "other", "Who is this?"))
    run_day(store, clock, boxes, mailers, "2026-11-12", leads=leads, o=o)         # two days later: follow-up 1
    for mb in (a, b):
        for _, m in mb.sent:
            if str(m["Subject"]).startswith("Re: ") and str(m["To"]) != "owner@example.org":
                orig_box, orig = first[str(m["To"])]
                assert orig_box == mb.address and m["In-Reply-To"] == orig["Message-ID"]
                assert str(m["Subject"]) == "Re: " + str(orig["Subject"])
    followed = [str(m["To"]) for mb in (a, b) for _, m in mb.sent if "quick follow-up" in body_text(m)]
    assert sorted(followed) == sorted(set(first) - {replier})
    run_day(store, clock, boxes, mailers, "2026-11-16", leads=leads, o=o)         # day 5 fell on a Sunday: Monday
    last = [str(m["To"]) for mb in (a, b) for _, m in mb.sent if "Last note from me" in body_text(m)]
    assert sorted(last) == sorted(set(first) - {replier})
    run_day(store, clock, boxes, mailers, "2026-11-23", leads=leads)
    assert sum(len(mb.sent) for mb in (a, b)) == 6 + 5 + 5 + 1      # ... + the alert to the owner about the reply
    assert [ld.status for ld in leads if ld.lead_id == "AUS-1"] == ["Replied - read it"]
    assert {ld.status for ld in leads if ld.lead_id != "AUS-1"} == {"Emailed - no reply"}


def test_a_plain_yes_gets_the_overview_at_once_and_the_owner_is_told(tmp_path, monkeypatch):
    pdf = tmp_path / "brochure.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    o = outreach_config(auto_reply={"enabled": True, "attachment": str(pdf)})
    client, session = sheet({"Leads US": [lead_row(1, person="Dana Cole (owner)", phone="+1 512-555-0101"), lead_row(2)]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, client=client, o=o, max_emails=2).run()
    assert status_of(session, "Leads US", "AUS-1") == "Emailed"
    mb.inbox += [InboxEvent("reply", "owner1@business1.com", "positive", "Yes please, send it over."),
                 InboxEvent("reply", "owner2@business2.com", "positive", "Not sure what this is. Do you have prices?")]
    clock.sleep(3600)
    code, summary = engine(store, clock, [box(1)], {mb.address: mb}, client=client, o=o, max_emails=0).run()
    assert summary["positive"] == 2 and summary["overviews"] == 1
    overview = [m for _, m in mb.sent if "overview is attached" in body_text(m)]
    assert [str(m["To"]) for m in overview] == ["owner1@business1.com"]
    assert [p.get_filename() for p in overview[0].iter_attachments()] == ["Aurenflow-brochure.pdf"]
    assert body_text(overview[0]).startswith("Hi Dana,")
    text = body_text(overview[0])                      # it closes on a call (Ravik, 19 Dec 2026)
    assert "quick 5-minute call" in text and "short Google Meet" in text
    phone = o["sender"]["phone"]
    assert (f"call or WhatsApp me on {phone}" in text) if phone else ("by phone or a short Google Meet" in text)
    alert = [m for _, m in mb.sent if str(m["To"]) == "owner@example.org"]
    assert len(alert) == 1 and "2 new replies" in str(alert[0]["Subject"])
    assert "overview PDF went back to them automatically" in body_text(alert[0])
    assert status_of(session, "Leads US", "AUS-1") == "Interested - call now"
    replies = tab(session, "Replies")
    assert {r["Reply Type"] for r in replies} == {"Interested"} and len(replies) == 2


def test_a_no_removes_the_business_for_good(tmp_path):
    client, session = sheet({"Leads US": [lead_row(1, phone="+1 512-555-0101")]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, client=client, max_emails=1).run()
    mb.inbox.append(InboxEvent("reply", "owner1@business1.com", "negative", "No thanks, remove us."))
    clock.sleep(3600)
    engine(store, clock, [box(1)], {mb.address: mb}, client=client, max_emails=0).run()
    assert status_of(session, "Leads US", "AUS-1") == "Not interested (opted out)"
    dnc = {r["Email or Phone"] for r in tab(session, "Do Not Contact")}
    assert {"owner1@business1.com", "+15125550101"} <= dnc
    clock.sleep(3 * 86400)
    before = len(mb.sent)
    engine(store, clock, [box(1)], {mb.address: mb}, client=client).run()
    assert len(mb.sent) == before                       # no follow-up, nothing


def test_bad_addresses_are_never_sent_and_too_many_bounces_pause_the_mailbox(tmp_path):
    clock = Clock()
    leads = make_leads(120)
    leads[0].emails = ["noreply@ausbiz1.com"]           # nobody reads it
    leads[1].emails = ["owner@deadsite.com"]            # its domain has no mail server
    rejected = {ld.emails[0] for ld in leads[10:60:5]}  # ten addresses the server refuses
    mb = FakeMailbox("sender1@gmail.com", clock=clock, invalid=rejected)
    store = Store(str(tmp_path / "o.sqlite"))
    out = run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-10", leads=leads, dead_domains=["deadsite.com"])
    assert not {"noreply@ausbiz1.com", "owner@deadsite.com"} & set(mb.to())
    assert leads[0].status == leads[1].status == "No usable e-mail"
    assert {r["email"] for r in store.q("SELECT email FROM skipped")} == {"noreply@ausbiz1.com", "owner@deadsite.com"}
    st = store.box(mb.address)
    assert st["paused_until"] > clock.now() and "bounced" in st["pause_reason"]
    assert any("SENDING PAUSED" in n for _, s in out for n in s["notes"])
    assert all(ld.status == "Email bounced" for ld in leads if ld.emails[0] in rejected and ld.status != "")
    sent_then = len(mb.sent)
    clock.set("2026-11-10 20:00")
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
    assert len([m for _, m in mb.sent if str(m["To"]) != "owner@example.org"]) == \
        len([m for _, m in mb.sent[:sent_then] if str(m["To"]) != "owner@example.org"])   # paused: nothing more


def test_the_providers_limit_pauses_that_mailbox_only_and_it_restarts_lower(tmp_path):
    clock = Clock()
    a = FakeMailbox("sender1@gmail.com", clock=clock, limit_at=30)
    b = FakeMailbox("sender2@gmail.com", clock=clock)
    boxes, mailers = [box(1), box(2)], {a.address: a, b.address: b}
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(900)
    o = outreach_config(email={"follow_up_days": []})
    run_day(store, clock, boxes, mailers, "2026-11-10", leads=leads, o=o)
    assert len(a.sent) == 30 and len([m for _, m in b.sent if str(m["To"]) != "owner@example.org"]) == 50
    st = store.box(a.address)
    assert "sending limit" in st["pause_reason"] and st["ceiling"] == 50          # never under the first step
    alerts = [m for _, m in b.sent if str(m["To"]) == "owner@example.org"]
    assert alerts and "SENDING PAUSED" in body_text(alerts[0])                    # told through the other mailbox
    a.limit_at = 0
    run_day(store, clock, boxes, mailers, "2026-11-11", leads=leads, o=o)
    assert len(a.sent) - 30 == 50                       # back at the first step, not at 100
    d = ramp.describe(store, o, box(1), "2026-11-11", clock.now())
    assert d["ceiling"] == 50 and not d["paused_until"]


def test_a_spam_block_stops_the_mailbox_for_two_days(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock, block_at=12)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(300)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-10", leads=leads)
    assert len(mb.sent) == 11
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-11", leads=leads)
    assert len(mb.sent) == 11                           # still paused
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-11-13", leads=leads)
    assert 11 < len(mb.sent) <= 11 + 50


def test_uk_only_limited_companies_are_emailed_and_the_email_says_where_the_address_came_from(tmp_path):
    client, session = sheet({"Leads UK": [lead_row(1, prefix="MAN", name="Northern Barbell Ltd", legal="Ltd/LLP/PLC"),
                                          lead_row(2, prefix="MAN", name="Dave's Gym")]})
    clock = Clock("2026-11-10 10:00", "Europe/London")
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    code, summary = engine(store, clock, [box(1)], {mb.address: mb}, client=client, codes=("gb",)).run()
    assert mb.to() == ["owner1@business1.com"] and summary["not_emailed_by_rule"] == 1
    text = body_text(mb.sent[0][1])
    assert 'I found this address on your website or public listing; reply "delete" and I erase it.' in text
    assert "Manchester" in text and status_of(session, "Leads UK", "MAN-2") == ""
    assert any("country's rules ask for consent" in n for n in summary["notes"])


def test_emails_go_out_in_each_business_own_office_hours(tmp_path):
    # 9-to-5 at the business, plus 7:00-9:00 and 17:00-20:00 around it for what is left over (owner, 19 Dec 2026)
    clock = Clock("2026-11-10 08:00", "America/Chicago")           # 9:00 in New York, 6:00 in Los Angeles
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = (make_leads(3, prefix="AUS", tz="America/Chicago") + make_leads(3, prefix="NYC", tz="America/New_York")
             + make_leads(3, prefix="LAX", tz="America/Los_Angeles"))
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
    sent = [a.split("@")[1][:3] for a in mb.to()]
    assert "lax" not in sent and sent[:3] == ["nyc"] * 3           # Los Angeles still asleep; the 9-to-5 one first
    clock.set("2026-11-10 21:00", "America/Chicago")               # 19:00 in Los Angeles; Austin and New York closed
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
    assert {a.split("@")[1][:3] for a in mb.to()[len(sent):]} <= {"lax"} and "lax" in {a.split("@")[1][:3] for a in mb.to()}
    clock.set("2026-11-14 11:00", "America/Chicago")               # a Saturday
    before = len(mb.sent)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
    assert len(mb.sent) == before


def test_the_owner_s_own_status_and_the_do_not_contact_tab_are_respected_and_one_business_gets_one_email(tmp_path):
    rows = [lead_row(1, status="Customer"), lead_row(2), lead_row(3, name="Iron Temple 2 Austin", email="info@business2.com",
                                                                 website="https://www.business2.com/contact"),
            lead_row(4, signals="Objects to advertising"), lead_row(5, email="hello@blocked.com")]
    client, session = sheet({"Leads US": rows})
    session.tabs["Do Not Contact"] = {"id": 77, "rows": [["Email or Phone", "Reason", "Added", "Source"],
                                                         ["@blocked.com", "asked by phone"]]}
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, client=client).run()
    assert mb.to() == ["owner2@business2.com"]


def test_the_spam_test_goes_only_to_the_test_addresses_and_leaves_no_trace(tmp_path):
    client, session = sheet({"Leads US": [lead_row(1), lead_row(2)]})
    clock = Clock("2026-11-14 23:00")                               # any time of day
    a, b = FakeMailbox("sender1@gmail.com", clock=clock), FakeMailbox("sender2@outlook.com", "outlook", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    code, summary = engine(store, clock, [box(1), box(2, "outlook")], {a.address: a, b.address: b}, client=client,
                           test_to=["me@gmail.com", "me@outlook.com"]).run()
    assert code == 0 and sorted(a.to()) == sorted(b.to()) == ["me@gmail.com", "me@outlook.com"]
    assert "Iron Temple" in body_text(a.sent[0][1])
    assert store.q("SELECT * FROM threads") == [] and store.q("SELECT * FROM sends") == []
    assert status_of(session, "Leads US", "AUS-1") == ""


def test_a_mailbox_whose_login_fails_is_left_out_and_the_others_carry_on(tmp_path):
    clock = Clock()
    a = FakeMailbox("sender1@gmail.com", clock=clock, login_problem="sender1@gmail.com: the login was refused")
    b = FakeMailbox("sender2@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    code, summary = engine(store, clock, [box(1), box(2), MailboxConfig(3, "gmail", "")], {a.address: a, b.address: b},
                           leads=make_leads(40)).run()
    assert code == 2 and a.sent == [] and len([t for t in b.to() if t != "owner@example.org"]) > 0
    assert any("mailbox 3" in n and "ADDRESS is missing" in n for n in summary["notes"])
    assert any("login was refused" in body_text(m) for _, m in b.sent if str(m["To"]) == "owner@example.org")


def test_live_needs_the_postal_address_for_the_us(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    o = outreach_config(sender={"postal_address": ""})
    code, summary = engine(Store(str(tmp_path / "o.sqlite")), clock, [box(1)], {mb.address: mb}, leads=make_leads(3), o=o).run()
    assert code == 1 and "POSTAL_ADDRESS" in summary["notes"][0] and mb.sent == []


def test_whatsapp_queue_takes_published_numbers_of_businesses_email_cannot_reach(tmp_path):
    rows = [lead_row(1, email=" ", whatsapp="+1 512-555-0111"), lead_row(2, whatsapp="+1 512-555-0122"),
            lead_row(3, email=" ", phone="+1 512-555-0133")]
    client, session = sheet({"Leads US": rows})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, client=client).run()
    queue = tab(session, "WhatsApp Queue")
    assert [r["Lead ID"] for r in queue] == ["AUS-1"]              # 2 gets the e-mail; 3 publishes no WhatsApp number
    assert queue[0]["Open Chat"].startswith("https://wa.me/15125550111?text=") and "STOP" in queue[0]["Message"]
    # the owner sent it and they said no
    wa = session.tabs["WhatsApp Queue"]["rows"]
    wa[1][wa[0].index("Result")] = "Not interested"
    clock.sleep(3600)
    engine(store, clock, [box(1)], {mb.address: mb}, client=client).run()
    assert status_of(session, "Leads US", "AUS-1") == "Not interested (opted out)"
    assert len(tab(session, "WhatsApp Queue")) == 1


def test_the_dashboard_tab_shows_everything_at_a_glance(tmp_path):
    client, session = sheet({"Leads US": [lead_row(i) for i in range(1, 9)]})
    clock = Clock()
    a = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    boxes = [box(1), MailboxConfig(2, "outlook", "me@outlook.com")]          # the second one is not set up yet
    engine(store, clock, boxes, {a.address: a}, client=client, max_emails=3).run()
    a.inbox.append(InboxEvent("reply", a.to()[0], "other", "Who is this?"))
    clock.sleep(3600)
    engine(store, clock, boxes, {a.address: a}, client=client, max_emails=0).run()
    rows = {r["What"]: r for r in tab(session, "Dashboard")}
    assert rows["Mode"]["Now"].startswith("LIVE")
    assert rows["Mailbox 1 (gmail) sender1@gmail.com"]["Now"] == "sent 3 of 50 today"
    assert rows["Mailbox 2 (outlook) me@outlook.com"]["Now"].startswith("NOT SET UP: OUTLOOK_CLIENT_ID")
    assert rows["Businesses written to"]["Now"] == 3 and rows["Replies"]["Details"].startswith("interested 0; other 1")
    assert rows["Businesses in Leads US"]["Now"] == 8 and rows["Businesses in Leads US"]["Details"].endswith(": 5")
    assert "answer the businesses that replied (1" in rows["What to do now"]["Now"]


def test_first_emails_carry_the_brochure_and_say_so_and_mention_the_ads(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))          # no own copy: the PDF named in auto_reply
    pdf = tmp_path / "brochure.pdf"
    pdf.write_bytes(b"%PDF-1.4 brochure")
    o = outreach_config(email={"attachment": "brochure", "follow_up_days": [1, 2]},
                        auto_reply={"enabled": True, "attachment": str(pdf)})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(4)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=leads, o=o)
    first = [m for _, m in mb.sent]
    assert len(first) == 4
    for m in first:
        assert [p.get_filename() for p in m.iter_attachments()] == ["Aurenflow-brochure.pdf"]
        assert next(m.iter_attachments()).get_content() == b"%PDF-1.4 brochure"
        text = body_text(m)
        assert "attached" in text and "5-minute call" in text
        assert "Shall I send you" not in text
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-02", leads=leads, o=o)
    follow = [m for _, m in mb.sent[4:]]
    assert len(follow) == 4 and all(not list(m.iter_attachments()) for m in follow)


def test_every_outreach_email_carries_the_brochure_follow_ups_too(tmp_path, monkeypatch):
    """The owner (20 Dec 2026): the approved brochure on every outreach e-mail, first e-mails and follow-ups, and
    no e-mail still asks "Shall I send the overview?" when it is attached."""
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "brochure.pdf").write_bytes(b"%PDF-1.4 v5")             # what  wr pdf  puts in place
    o = outreach_config(email={"attachment": "brochure", "attach_follow_ups": True, "follow_up_days": [1, 2]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        run_day(store, clock, [box(1)], {mb.address: mb}, day, leads=leads, o=o)
    sent = [m for _, m in mb.sent if str(m["To"]) != "owner@example.org"]
    assert len(sent) == 9                                             # first e-mail and two follow-ups each
    for m in sent:
        assert [(p.get_filename(), p.get_content()) for p in m.iter_attachments()] == [("Aurenflow-brochure.pdf",
                                                                                        b"%PDF-1.4 v5")]
        text = body_text(m)
        assert "Shall I send" not in text and "I'll send the 3-page overview" not in text, text
        assert "attached" in text or "the offer stands" in text, text


def test_the_robots_own_settings_put_the_brochure_on_the_follow_ups_only_and_cap_gmail_at_100():
    """The owner: no PDF on the first e-mail, the v5 brochure on the follow-ups (21 Dec 2026); Gmail slowly up to 100
    a day, a new mailbox starting at 6 (22-23 Dec 2026)."""
    from worldreach.outreach import config as C

    o = C.load()
    assert o["email"]["attachment"] == "" and o["email"]["attach_follow_ups"] is True
    assert o["ramp"]["gmail"][:6] == [6, 8, 10, 15, 20, 30] and max(o["ramp"]["gmail"]) == 100
    assert o["ramp"]["max_24h"]["gmail"] == 100
    assert 3 <= o["email"]["follow_up_days"][0] <= 5


def test_no_pdf_on_the_first_email_the_brochure_on_the_follow_up_and_it_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "brochure.pdf").write_bytes(b"%PDF-1.4 v5")
    o = outreach_config(email={"attachment": "", "attach_follow_ups": True, "follow_up_days": [1, 2]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=leads, o=o)
    first = [m for _, m in mb.sent if str(m["To"]) != "owner@example.org"]
    assert len(first) == 3
    for m in first:
        assert not list(m.iter_attachments())
        assert "attached" not in body_text(m) and "Shall I send the 3-page overview?" in body_text(m)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-02", leads=leads, o=o)
    follow = [m for _, m in mb.sent if str(m["To"]) != "owner@example.org"][3:]
    assert len(follow) == 3
    for m in follow:
        assert [(p.get_filename(), p.get_content()) for p in m.iter_attachments()] == [("Aurenflow-brochure.pdf",
                                                                                        b"%PDF-1.4 v5")]
        assert "attached" in body_text(m) and "Shall I send" not in body_text(m)


def test_follow_ups_owed_come_before_new_first_emails(tmp_path, monkeypatch):
    """Owner, 21 Dec 2026: every business gets its follow-up; a mailbox at its daily limit starts no new businesses
    while follow-ups are owed, and the first follow-ups inside their window go first."""
    from worldreach.outreach import engine as E

    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    o = outreach_config(email={"attachment": "", "attach_follow_ups": False, "follow_up_days": [1, 2]},
                        ramp={"gmail": [3], "max_24h": {"gmail": 3}})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(20)
    for day in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"):
        run_day(store, clock, [box(1)], {mb.address: mb}, day, leads=leads, o=o)
    threads = store.q("SELECT step, first_sent, last_sent FROM threads")
    per_day = store.q("SELECT day, COUNT(*) AS n FROM sends WHERE status='sent' GROUP BY day")
    assert per_day and all(r["n"] <= 3 for r in per_day)                     # the daily limit holds
    # every business that got a first e-mail before the last day got its first follow-up
    assert threads and all(t["step"] >= 2 for t in threads if t["first_sent"] < clock.now() - 1.5 * 86400)
    # many follow-ups owed in the next days but none today: today's places go to new businesses (owner, 23 Dec 2026)
    store2 = Store(str(tmp_path / "o2.sqlite"))
    clock.set("2026-12-07 07:00", "America/Chicago")
    for i in range(30):
        store2.conn.execute("INSERT INTO threads(email, lead_key, mailbox, stage, step, first_sent, last_sent, "
                            "next_due, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                            (f"owed{i}@ex{i}.com", f"k{i}", "sender1@gmail.com", "active", 1, clock.now() - 3 * 86400,
                             clock.now() - 3 * 86400, clock.now() + 86400 * (1 + i % 3), clock.now()))
    store2.conn.commit()
    o3 = outreach_config(email={"attachment": "", "attach_follow_ups": False, "follow_up_days": [4, 9]},
                         ramp={"gmail": [3], "max_24h": {"gmail": 3}})
    mb2 = FakeMailbox("sender1@gmail.com", clock=clock)
    run_day(store2, clock, [box(1)], {mb2.address: mb2}, "2026-12-07", leads=make_leads(5), o=o3)
    firsts = [m for _, m in mb2.sent if str(m["To"]) != "owner@example.org"]
    assert len(firsts) == 3 and all(not str(m["Subject"]).startswith("Re:") for m in firsts)
    # follow-ups due by the end of today keep their places: no new business takes them
    store3 = Store(str(tmp_path / "o3.sqlite"))
    clock.set("2026-12-08 07:00", "America/Chicago")
    for i in range(3):
        store3.conn.execute("INSERT INTO threads(email, lead_key, mailbox, stage, step, first_sent, last_sent, "
                            "next_due, updated_at, subject) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (f"today{i}@ex{i}.com", f"t{i}", "sender1@gmail.com", "active", 1, clock.now() - 4 * 86400,
                             clock.now() - 4 * 86400, clock.now() + 3600 * (2 + i), clock.now(), "hello"))
    store3.conn.commit()
    mb3 = FakeMailbox("sender1@gmail.com", clock=clock)
    run_day(store3, clock, [box(1)], {mb3.address: mb3}, "2026-12-08", leads=make_leads(5, start=50), o=o3)
    sent3 = [str(m["To"]) for _, m in mb3.sent if str(m["To"]) != "owner@example.org"]
    assert sorted(sent3) == [f"today{i}@ex{i}.com" for i in range(3)]
    now = 1000.0 * 86400
    late = {"step": 1, "first_sent": now - 9 * 86400, "next_due": now - 5 * 86400}
    fresh = {"step": 1, "first_sent": now - 4 * 86400, "next_due": now - 1}
    second = {"step": 2, "first_sent": now - 9 * 86400, "next_due": now - 6 * 86400}
    assert sorted([second, late, fresh], key=lambda t: E._follow_up_rank(t, now)) == [fresh, late, second]

def test_three_emails_first_then_the_next_day_and_the_day_after(tmp_path):
    o = outreach_config(email={"follow_up_days": [1, 2]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    per_day = {}
    for day in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"):     # Tuesday to Friday
        before = len(mb.sent)
        run_day(store, clock, [box(1)], {mb.address: mb}, day, leads=leads, o=o)
        per_day[day] = [str(m["To"]) for _, m in mb.sent[before:]]
    to = sorted(per_day["2026-12-01"])
    assert len(to) == 3
    assert sorted(per_day["2026-12-02"]) == to and sorted(per_day["2026-12-03"]) == to
    assert per_day["2026-12-04"] == []                                      # three e-mails, then quiet
    texts = [body_text(m) for _, m in mb.sent]
    assert sum("quick follow-up" in t for t in texts) == 3 and sum("Last note from me" in t for t in texts) == 3


def test_a_friday_start_follows_up_monday_and_tuesday_never_twice_a_day(tmp_path):
    o = outreach_config(email={"follow_up_days": [1, 2]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(2)
    sent = {}
    for day in ("2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09"):     # Friday, Monday, Tuesday, Wednesday
        before = len(mb.sent)
        run_day(store, clock, [box(1)], {mb.address: mb}, day, leads=leads, o=o)
        sent[day] = len(mb.sent) - before
    assert sent == {"2026-12-04": 2, "2026-12-07": 2, "2026-12-08": 2, "2026-12-09": 0}


def test_conversations_from_the_old_schedule_move_to_the_new_one(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(2)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=leads,
            o=outreach_config(email={"follow_up_days": [2, 5]}))
    before = len(mb.sent)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-02", leads=leads,
            o=outreach_config(email={"follow_up_days": [1, 2]}))
    assert len(mb.sent) - before == 2                                       # day 1 now, not day 2


def test_the_daily_summary_counts_the_last_24_hours(tmp_path):
    from worldreach.outreach.summary import summary_email

    o = outreach_config(email={"follow_up_days": [1, 2]})
    clock = Clock()
    a, b = FakeMailbox("sender1@gmail.com", clock=clock), FakeMailbox("sender2@gmail.com", clock=clock)
    boxes, mailers = [box(1), box(2)], {a.address: a, b.address: b}
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(6)
    run_day(store, clock, boxes, mailers, "2026-12-01", leads=leads, o=o)       # Tuesday: 6 first e-mails
    first = [str(m["To"]) for mb in (a, b) for _, m in mb.sent]
    for mb in (a, b):
        for _, m in mb.sent:
            if str(m["To"]) == first[0]:
                mb.inbox.append(InboxEvent("reply", first[0], "positive", "Yes, tell me more."))
            if str(m["To"]) == first[1]:
                mb.inbox.append(InboxEvent("reply", first[1], "negative", "No thanks."))
            if str(m["To"]) == first[2]:
                mb.inbox.append(InboxEvent("bounce", first[2]))
    run_day(store, clock, boxes, mailers, "2026-12-02", leads=leads, o=o)       # Wednesday: follow-ups to the other 3
    clock.set("2026-12-03 08:00", "Asia/Kolkata")
    subject, body = summary_email(store, o, boxes, clock.now(), tz="Asia/Kolkata", live=True)
    assert subject == "WorldReach daily: 3 sent, 2 replies, 1 interested"
    assert "E-mails sent:        3  (first e-mails 0, follow-ups 3)" in body
    assert "Bounced:             1" in body and "Positive replies:    1" in body and "Not interested:      1" in body
    assert "Answer these today" in body and "Yes, tell me more." in body
    assert "sender1@gmail.com" in body and "sender2@gmail.com" in body
    assert "Since the start: 6 businesses written to" in body


def test_at_most_two_emails_per_business_the_first_and_one_follow_up(tmp_path):
    o = outreach_config(email={"follow_up_days": [1], "attachment": ""})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    per_day = {}
    for day in ("2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09"):     # Friday, Monday, Tuesday, Wednesday
        before = len(mb.sent)
        run_day(store, clock, [box(1)], {mb.address: mb}, day, leads=leads, o=o)
        per_day[day] = len(mb.sent) - before
    assert per_day == {"2026-12-04": 3, "2026-12-07": 3, "2026-12-08": 0, "2026-12-09": 0}
    follow = [body_text(m) for _, m in mb.sent[3:]]
    assert all("quick follow-up" in t and "Shall I send the 3-page overview?" in t for t in follow)


def test_a_business_that_had_its_follow_up_under_the_old_plan_gets_no_more(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(2)
    old = outreach_config(email={"follow_up_days": [1, 2]})
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=leads, o=old)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-02", leads=leads, o=old)     # follow-up 1 sent
    before = len(mb.sent)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-03", leads=leads,
            o=outreach_config(email={"follow_up_days": [1]}))
    assert len(mb.sent) == before                       # 2 e-mails each, then nothing


def test_three_gmails_each_write_to_their_own_businesses_with_the_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    pdf = tmp_path / "brochure.pdf"
    pdf.write_bytes(b"%PDF-1.4 brochure")
    o = outreach_config(email={"attachment": "brochure", "follow_up_days": [1]},
                        auto_reply={"enabled": True, "attachment": str(pdf)})
    clock = Clock()
    boxes_ = [FakeMailbox(f"sender{i}@gmail.com", clock=clock) for i in (1, 2, 3)]
    mailers = {m.address: m for m in boxes_}
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(500)
    run_day(store, clock, [box(1), box(2), box(3)], mailers, "2026-12-01", leads=leads, o=o)
    firsts = [set(m.to()) for m in boxes_]
    assert [len(m.sent) for m in boxes_] == [50, 50, 50]              # each its own day-1 warm-up limit
    assert all(len(t) == 50 for t in firsts)                        # 50 different businesses each
    assert not (firsts[0] & firsts[1] or firsts[0] & firsts[2] or firsts[1] & firsts[2])   # nobody twice
    assert all(list(msg.iter_attachments()) for m in boxes_ for _, msg in m.sent)          # every one with the PDF
    for day in ("2026-12-02", "2026-12-03"):         # a follow-up due after office hours goes the next morning
        run_day(store, clock, [box(1), box(2), box(3)], mailers, day, leads=leads, o=o)
    for m, first in zip(boxes_, firsts):
        follow = [str(msg["To"]) for _, msg in m.sent if str(msg["Subject"]).startswith("Re: ")]
        own = {str(msg["To"]) for _, msg in m.sent if not str(msg["Subject"]).startswith("Re: ")}
        assert first <= set(follow) <= own                          # each follows up only its own businesses
        assert len(follow) == len(set(follow))                      # and each of them once
    every = [str(msg["To"]) for m in boxes_ for _, msg in m.sent if not str(msg["Subject"]).startswith("Re: ")]
    assert len(every) == len(set(every))                            # new businesses on days 2 and 3: still nobody twice


def test_the_warm_up_limit_holds_for_any_24_hours_across_the_us_evening_and_the_uk_morning(tmp_path):
    from datetime import datetime, timedelta, timezone

    o = outreach_config(email={"follow_up_days": []})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(400) + make_leads(400, prefix="MAN", tz="Europe/London", market="gb", country="GB",
                                         city="Manchester", legal="Ltd/LLP/PLC")
    start = datetime(2026, 12, 1, 0, 35, tzinfo=timezone.utc)
    for h in range(4 * 24):                              # four days, a run every hour like the robot ...
        if 14 <= h % 24 <= 20:
            continue                                     # ... but the tablet's Wi-Fi is down for a few hours a day
        clock.set((start + timedelta(hours=h)).strftime("%Y-%m-%d %H:%M"), "UTC")
        before = len(mb.sent)
        engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, o=o, codes=("us", "gb")).run()
        cap = int(store.box(mb.address).get("cap") or 0)
        times = [t for t, _ in mb.sent]
        if len(mb.sent) > before:                        # after every run: the last 24 hours within today's limit
            assert sum(1 for t in times if t > clock.now() - 86400) <= cap
    assert len(mb.sent) > 250                            # and it does send: 50, 100, 200 ... as planned


def test_a_second_provider_limit_within_a_week_halves_the_mailbox(tmp_path):
    clock = Clock()
    clock.set("2026-12-03 10:00", "America/Chicago")
    store = Store(str(tmp_path / "o.sqlite"))
    o = outreach_config()
    b = box(1)
    for i in range(175):
        store.conn.execute("INSERT INTO sends(email,lead_key,mailbox,step,msgid,sent_at,day,status) "
                           "VALUES(?,?,?,?,?,?,?,?)", (f"x{i}@a.com", "k", b.key, 1, "", clock.now() - 3600, "d", "sent"))
    ramp.on_limit(store, o, b, "2026-12-03", clock.now(), "550 5.4.5 Daily user sending limit exceeded")
    assert store.box(b.key)["ceiling"] == 148
    clock.sleep(2 * 86400)
    for i in range(47):
        store.conn.execute("INSERT INTO sends(email,lead_key,mailbox,step,msgid,sent_at,day,status) "
                           "VALUES(?,?,?,?,?,?,?,?)", (f"y{i}@a.com", "k", b.key, 1, "", clock.now() - 3600, "d", "sent"))
    until = ramp.on_limit(store, o, b, "2026-12-05", clock.now(), "550 5.4.5 Daily user sending limit exceeded")
    st = store.box(b.key)
    assert st["ceiling"] == 23 and "second time" in st["pause_reason"]
    assert until - clock.now() == 40 * 3600


def test_room_in_any_24_hours_is_never_more_than_the_days_warm_up_limit(tmp_path):
    clock = Clock()
    clock.set("2026-12-04 09:00", "Europe/London")
    store = Store(str(tmp_path / "o.sqlite"))
    o = outreach_config()
    b = box(1)
    store.set_box(b.key, step=1, cap_day="2026-12-04", cap=100)        # warm-up day 2: 100 a day
    for i in range(75):                                               # yesterday evening's e-mails, 12 hours ago
        store.conn.execute("INSERT INTO sends(email,lead_key,mailbox,step,msgid,sent_at,day,status) "
                           "VALUES(?,?,?,?,?,?,?,?)", (f"x{i}@a.com", "k", b.key, 1, "", clock.now() - 12 * 3600,
                                                       "2026-12-03", "sent"))
    assert ramp.room_24h(store, o, b, clock.now()) == 25              # not 480 - 75: Gmail counts any 24 hours
    clock.sleep(12 * 3600 + 60)
    assert ramp.room_24h(store, o, b, clock.now()) == 100             # once they are 24 hours old


def test_the_spam_test_works_while_follow_ups_are_due_and_skips_a_paused_mailbox(tmp_path):
    o = outreach_config(email={"follow_up_days": [1]})
    clock = Clock()
    a, b = FakeMailbox("sender1@gmail.com", clock=clock), FakeMailbox("sender2@gmail.com", clock=clock)
    mailers = {a.address: a, b.address: b}
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(200)
    run_day(store, clock, [box(1), box(2)], mailers, "2026-12-04", leads=leads, o=o)        # Friday
    store.set_box(b.address, paused_until=clock.now() + 86400, pause_reason="the provider's sending limit")
    clock.set("2026-12-06 08:00", "Asia/Kolkata")                     # Sunday: follow-ups due, no office hours
    assert store.q("SELECT COUNT(*) AS n FROM threads WHERE next_due <= ?", (clock.now(),))[0]["n"] > 0
    before = (len(a.sent), len(b.sent))
    code, summary = engine(store, clock, [box(1), box(2)], mailers, leads=leads, o=o, test_to=["me@gmail.com"]).run()
    assert [str(m["To"]) for _, m in a.sent[before[0]:]] == ["me@gmail.com"]
    msg = a.sent[-1][1]
    assert not str(msg["Subject"]).startswith("Re: ")                 # a first e-mail, not a due follow-up
    assert len(b.sent) == before[1]                                   # the paused mailbox sends nothing
    assert any("paused" in n for n in summary["notes"])


def test_lead_fit_skips_chains_suppliers_attractions_shops_and_helpdesks_but_not_small_look_alikes():
    from worldreach.outreach import config as C
    from worldreach.outreach.fit import helpdesk, misfit

    gb = C.load_market("gb")
    assert "salon services" in gb.chains and "sports direct" in gb.chains
    lead = lambda name, cat="gym", label="Gym / Fitness", emails=("owner@x.co.uk",): make_leads(  # noqa: E731
        1, category=cat, prefix="MAN", country="GB", market="gb")[0].__class__(
        key="k", business=name, category_key=cat, category_label=label, emails=list(emails), country="GB", market="gb")
    # the two that went wrong, and their kin
    assert misfit(lead("Sports Direct Manchester"), gb.chains).startswith("chain")
    assert misfit(lead("Sally Salon Services", "salon", "Hair / Beauty / Barber"), gb.chains)
    assert misfit(lead("Northern Hair & Beauty Supplies", "salon", "Hair / Beauty / Barber"), gb.chains) == \
        "supplier or wholesaler"
    assert misfit(lead("Peak Outdoor Sports Store"), gb.chains).startswith("a shop")
    assert misfit(lead("Manchester Museum", "cafe", "Cafe"), gb.chains) == "tourist attraction"
    assert misfit(lead("Acme Leisure Holdings"), gb.chains) == "big company or franchise"
    assert misfit(lead("Iron Temple", emails=("support@irontemple.co.uk", "events@irontemple.co.uk")),
                  gb.chains) == "only a helpdesk inbox"
    # small businesses with look-alike words still get the e-mail
    for name, cat, label in [("Joe's Barber Shop", "salon", "Hair / Beauty / Barber"), ("Pizza Palace", "restaurant",
                             "Restaurant"), ("The Warehouse Gym", "gym", "Gym"), ("Fight Arena", "martial_arts",
                             "Martial arts school"), ("Iron Temple Fitness Ltd", "gym", "Gym")]:
        assert misfit(lead(name, cat, label), gb.chains) == "", name
    assert helpdesk("customerservice@x.com") and helpdesk("Support@x.com") and helpdesk("online@x.com")
    assert helpdesk("catering@x.com") and helpdesk("marketing@x.com") and not helpdesk("sarah@x.com")
    assert not helpdesk("info@x.com")                  # the usual small-business inbox stays


def test_a_named_owner_is_written_to_first_and_a_helpdesk_address_is_passed_over(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    leads[2].person = "Dana Cole (owner)"
    leads[1].emails = ["support@ausbiz2.com", "dana@ausbiz2.com"]
    leads.append(make_leads(1, start=9)[0])
    leads[3].business = "Planet Fitness Austin"
    clock.set("2026-12-01 10:35")
    code, summary = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=10).run()
    to = [str(m["To"]) for _, m in mb.sent]
    assert to[0] == "owner3@ausbiz3.com"                # the named owner first
    assert "dana@ausbiz2.com" in to and "support@ausbiz2.com" not in to
    assert not any("ausbiz9" in t for t in to)          # the chain is left out
    assert summary["not_a_fit"] == 1 and any("poor fit" in n for n in summary["notes"])


def test_a_reply_written_by_a_machine_never_counts_as_interested(tmp_path):
    from worldreach.outreach.classify import classify_reply

    for text in ["Thank you for contacting Acme. Your case number is 12345.", "We have received your request.",
                 "Ticket #A-4431 has been created", "Thank you for contacting us, yes we are interested"]:
        assert classify_reply("Re: hello", text) == "auto", text
    assert classify_reply("Re: hello", "Yes please, send it over.") == "positive"
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(2)
    clock.set("2026-12-01 10:35")
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=2).run()
    sent_at = {str(m["To"]): t for t, m in mb.sent}
    a, b = sorted(sent_at)
    mb.inbox += [InboxEvent("reply", a, "positive", "Yes, send it.", at=sent_at[a] + 40),        # 40 s later: a machine
                 InboxEvent("reply", b, "positive", "Yes please, send it.", at=sent_at[b] + 3600)]  # an hour: a person
    clock.sleep(3600)
    code, summary = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=0).run()
    assert summary["positive"] == 1
    assert store.thread(a)["stage"] == "active" and store.thread(b)["stage"] == "replied"


def test_the_daily_report_shows_spam_blocks_apart_and_the_7_day_reply_rate(tmp_path):
    from worldreach.outreach.classify import bounce_reason
    from worldreach.outreach.summary import summary_email

    assert bounce_reason("550 5.7.1 Gmail has detected that this message is likely unsolicited mail") == "blocked"
    assert bounce_reason("550 5.1.1 The email account that you tried to reach does not exist") == "not_found"
    o = outreach_config(email={"follow_up_days": [4, 9]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(20)
    run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-07", leads=leads, o=o)
    to = sorted({str(m["To"]) for _, m in mb.sent})
    mb.inbox += [InboxEvent("bounce", to[0], "blocked"), InboxEvent("bounce", to[1], "not_found"),
                 InboxEvent("reply", to[2], "other", "Who is this?", at=clock.now() + 7200)]
    clock.sleep(7200)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, o=o, max_emails=0).run()
    subject, body = summary_email(store, o, [box(1)], clock.now(), tz="Asia/Kolkata", live=True)
    assert "address not found: 1" in body and "blocked by Gmail or another mail server as spam (5.7.1): 1" in body
    assert f"Reply rate, last 7 days: {100 / len(to):.1f}% (1 of {len(to)} businesses" in body
    assert "benchmark 5%, aim 10%: at or above the benchmark" in body       # 1 of 20 = 5%
    assert ramp.bounce_window(store, mb.address, clock.now())[1] == 2      # the brake counts both, as before


def test_the_laptops_ai_adds_a_suggested_answer_to_the_owners_alert_and_changes_nothing_else(tmp_path, monkeypatch):
    from worldreach.outreach import localai

    asked = []

    def fake_help(**kw):
        asked.append(kw)
        return {"reads_as": "question", "summary": "They ask about prices.", "suggested": "Hi, happy to explain.\n\nRavik"}

    monkeypatch.setattr(localai, "enabled", lambda: True)
    monkeypatch.setattr(localai, "reply_help", fake_help)
    client, session = sheet({"Leads US": [lead_row(1)]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, client=client, max_emails=1).run()
    mb.inbox.append(InboxEvent("reply", "owner1@business1.com", "positive", "Do you have prices?"))
    clock.sleep(3600)
    code, summary = engine(store, clock, [box(1)], {mb.address: mb}, client=client, max_emails=0).run()
    assert summary["positive"] == 1                                   # the robot's own decision stands
    alert = [m for _, m in mb.sent if str(m["To"]) == "owner@example.org"]
    text = body_text(alert[0])
    assert "The laptop's AI reads this as: asks a question - They ask about prices." in text
    assert "Hi, happy to explain." in text
    assert asked[0]["their_text"] == "Do you have prices?" and "price" in asked[0]["rules"]
    assert "phone" in asked[0]                                    # the number for the call close, from the settings


def test_without_the_laptops_ai_the_alert_is_as_before(tmp_path, monkeypatch):
    monkeypatch.delenv("LOCAL_AI_URL", raising=False)
    client, session = sheet({"Leads US": [lead_row(1)]})
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    engine(store, clock, [box(1)], {mb.address: mb}, client=client, max_emails=1).run()
    mb.inbox.append(InboxEvent("reply", "owner1@business1.com", "positive", "Do you have prices?"))
    clock.sleep(3600)
    engine(store, clock, [box(1)], {mb.address: mb}, client=client, max_emails=0).run()
    alert = [m for _, m in mb.sent if str(m["To"]) == "owner@example.org"]
    assert "laptop" not in body_text(alert[0])


def test_a_new_plan_keeps_each_mailbox_at_the_level_it_reached_and_it_climbs_one_step_a_clean_day(tmp_path):
    """Owner, 22-23 Dec 2026: older mailboxes go from about 50 toward 100 in small daily steps, never back to 6."""
    o = outreach_config(ramp={"gmail": [6, 8, 10, 15, 20, 30, 40, 50, 60, 70, 80, 90, 100], "max_24h": {"gmail": 100}})
    clock = Clock()
    store = Store(str(tmp_path / "o.sqlite"))
    b = box(1)
    clock.set("2026-12-22 12:00", "America/Chicago")
    for i in range(50):              # yesterday, on the old plan (30, 40, 50: step 2), it sent its 50
        store.conn.execute("INSERT INTO sends(email, lead_key, mailbox, step, day, sent_at, status) "
                           "VALUES(?,?,?,?,?,?,?)", (f"a{i}@ex.com", f"k{i}", b.key, 1, "2026-12-22", clock.now() - i,
                                                    "sent"))
    store.set_box(b.key, step=2, cap=50, cap_day="2026-12-22")
    clock.set("2026-12-23 09:00", "America/Chicago")
    assert ramp.today_cap(store, o, b, "2026-12-23", clock.now()) == 60          # 50 reached, a clean day: one step
    new = box(2)
    assert ramp.today_cap(store, o, new, "2026-12-23", clock.now()) == 6          # a new mailbox starts at 6

"""The qualifier (owner, 22 Dec 2026, WorldReach only): skip chains, franchises and larger firms before a first
e-mail, by their website; never drop a small single-location business on a word like "nationwide"."""
from __future__ import annotations

from outreach_helpers import Clock, FakeMailbox, box, make_leads, outreach_config
from test_engine import run_day

from worldreach.outreach import qualify as Q
from worldreach.outreach.store import Store


def found(text: str, *, location_pages: int = 0, addresses: int = 0) -> dict:
    return {"pages": [("https://x.example/", text)], "location_pages": location_pages, "addresses": addresses}


def test_franchises_and_three_or_more_locations_are_skipped_by_the_rules():
    assert Q.rules(found("Fiber-Seal is a franchise system. Own a Fiber-Seal franchise."))[0].startswith("franchise")
    assert Q.rules(found("Locations Find a salon Own a Franchise"))[0] == 'franchise (its website says "Own a Franchise")'
    assert Q.rules(found("Each studio is independently owned and operated by a franchisee."))[0].startswith("franchise")
    # a law firm whose clients are sports franchises, a franchise lawyer, a review: no reason
    assert Q.rules(found("We advise professional team franchises and sports franchise ownership."))[0] == ""
    assert Q.rules(found("Franchise law: we represent franchisees in franchise disputes."))[0] == ""
    assert Q.rules(found("I’ve trained at 5+ martial arts gyms, and this one is in a class of its own."))[0] == ""
    assert Q.rules(found("Visit one of our 5 studios in Manhattan and Brooklyn."))[0] == "5 or more locations (its website)"
    assert Q.rules(found("We now have three convenient locations."))[0].startswith("3 or more")
    # DanceBody: a "select your location" page that links a page per studio
    assert Q.rules(found("Select your location", location_pages=5))[0] == "5 locations listed on its website"
    assert Q.rules(found("Our Locations", addresses=3))[0] == "3 locations listed on its website"


def test_nationwide_one_or_two_locations_are_no_reason_on_their_own():
    why, hints = Q.rules(found("Family-owned since 1985. We ship nationwide from our shop in Queens."))
    assert why == "" and hints == ["nationwide"]
    why, hints = Q.rules(found("Our two locations in Brooklyn", location_pages=2))
    assert why == "" and "the website lists two locations" in hints
    # Training Zone NYC: one /locations/queens link, "the only location"
    assert Q.rules(found("94-00 Liberty Ave (the only location)", location_pages=1)) == ("", [])
    assert Q.rules(found("The only location of our 3 locations? No: the only location.", location_pages=1))[0] == ""


def test_the_model_decides_the_rest_and_nothing_judged_means_kept(tmp_path):
    store = Store(str(tmp_path / "o.sqlite"))
    lead = make_leads(1)[0]
    asked = []

    def ask(system, user):
        asked.append(user)
        return {"own_locations": ["Brooklyn"], "franchise": False, "staff_on_website": 40, "reason": "40 attorneys"}

    q = Q.Qualifier(store, read_fn=lambda w: found("Nationwide personal injury firm. " * 20), ask_fn=ask)
    assert q.judge(lead) == (False, "larger firm: 40 staff on its website (40 attorneys)")
    assert "Signs on the website (not proof on their own): nationwide" in asked[0]
    assert q.judge(lead) == (False, "larger firm: 40 staff on its website (40 attorneys)") and len(asked) == 1     # remembered
    # the model off or the website down: kept, and not remembered (tried again on another run)
    lead2 = make_leads(1, start=2)[0]
    q2 = Q.Qualifier(store, read_fn=lambda w: found("A small studio run by its owner. " * 10), ask_fn=lambda s, u: None)
    assert q2.judge(lead2) == (True, "the laptop's AI did not answer; kept") and q2.cached(lead2) is None
    q3 = Q.Qualifier(store, read_fn=lambda w: {"pages": [], "location_pages": 0, "addresses": 0}, ask_fn=ask)
    assert q3.judge(lead2)[0] is True and q3.cached(lead2) is None


def test_the_reading_budget_per_run_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(Q, "MAX_NEW_PER_RUN", 2)
    store = Store(str(tmp_path / "o.sqlite"))
    q = Q.Qualifier(store, read_fn=lambda w: found("A small studio run by its owner. " * 10),
                    ask_fn=lambda s, u: {"own_locations": ["SoHo"], "franchise": False, "staff_on_website": 0,
                                        "reason": "one studio, owner teaches"})
    leads = make_leads(3)
    assert [q.judge(ld) for ld in leads] == [(True, "one studio, owner teaches")] * 2 + [None]


def test_qualifier_on_skips_a_chain_before_the_first_email_and_off_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("WR_DATA_DIR", str(tmp_path / "data"))
    sites = {"https://ausbiz1.com": found("Book a class at one of our 12 studios nationwide."),
             "https://ausbiz2.com": found("Owner-run gym. We ship our merch nationwide. " * 10)}
    monkeypatch.setattr(Q, "read", lambda w: sites.get(w, found("A small gym run by its owner. " * 10)))
    monkeypatch.setattr(Q.localai, "ask_json_unbudgeted",
                        lambda s, u, schema, **kw: {"own_locations": ["Austin"], "franchise": False, "staff_on_website": 0,
                                           "reason": "owner-run gym"})
    for on, name in ((True, "on"), (False, "off")):
        o = outreach_config(email={"attachment": "", "attach_follow_ups": False, "qualifier": on},
                            ramp={"gmail": [3], "max_24h": {"gmail": 3}})
        clock = Clock()
        mb = FakeMailbox("sender1@gmail.com", clock=clock)
        store = Store(str(tmp_path / f"{name}.sqlite"))
        run_day(store, clock, [box(1)], {mb.address: mb}, "2026-12-01", leads=make_leads(5), o=o, live=True)
        to = sorted(str(m["To"]) for _, m in mb.sent if str(m["To"]) != "owner@example.org")
        if on:
            assert "owner1@ausbiz1.com" not in to and "owner2@ausbiz2.com" in to and len(to) == 3
            assert store.q("SELECT keep, by FROM qualified WHERE lead_key='k-AUS-1'")[0]["by"] == "rules"
        else:
            assert "owner1@ausbiz1.com" in to and len(to) == 3


def test_the_model_lists_own_locations_and_three_or_more_is_skipped(tmp_path):
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    text = found("DanceBody Studio Locations. Studios in NoMad and TriBeCa, Westport, Los Angeles, The Hamptons. " * 5)
    answers = iter([
        {"own_locations": ["NoMad", "TriBeCa", "Westport, CT", "Los Angeles"], "franchise": False, "staff_on_website": 0,
         "reason": "founder-led"},
        {"own_locations": ["Queens"], "franchise": False, "staff_on_website": 0, "reason": "movers, one office"},
        {"own_locations": ["Brooklyn"], "franchise": True, "staff_on_website": 0, "reason": "..."},
        {"own_locations": ["Manhattan"], "franchise": False, "staff_on_website": 6, "reason": "renovations since 1992"},
        {"own_locations": ["Suffolk County, NY", "Nassau County, NY", "Queens County, NY", "Long Island"],
         "franchise": False, "staff_on_website": 0, "reason": "we buy houses"},
        {"own_locations": ["Brooklyn, New York", "Amman, Jordan", "San Francisco"], "franchise": False,
         "staff_on_website": 1, "reason": "one lawyer, three offices"}])
    leads += make_leads(3, start=4)
    q = Q.Qualifier(store, read_fn=lambda w: text, ask_fn=lambda s, u: next(answers))
    assert q.judge(leads[0]) == (False, "4 locations: los angeles, nomad, tribeca, westport ct")
    assert q.judge(leads[1]) == (True, "movers, one office")
    assert q.judge(leads[2]) == (True, "...")        # the model's "franchise" alone, without the website saying so
    assert q.judge(leads[3]) == (True, "renovations since 1992")      # 30 years in business is not "larger"
    assert q.judge(leads[4]) == (True, "we buy houses")               # counties it serves are not its own places
    assert q.judge(leads[5]) == (True, "one lawyer, three offices")   # a one-person firm with a few small offices


def test_numbers_in_street_addresses_are_not_counts_of_locations():
    assert Q.rules(found("Visit us at 3318 Broadway locations open daily"))[0] == ""
    assert Q._counted("Jonsar Studios 9\nStudios in Queens") == 0                 # a number on another line
    assert Q._counted("Scalp Micropigmentation in 5 US Cities") == 0
    assert Q._counted("Scalp Micropigmentation in 5 US Cities", cities=True) == 5
    assert "the website names 5 cities" in Q.rules(found("Scalp Micropigmentation in 5 US Cities"))[1]


def test_a_slow_answer_does_not_switch_the_laptops_ai_off(monkeypatch):
    from worldreach.outreach import localai

    monkeypatch.setenv("LOCAL_AI_URL", "http://127.0.0.1:9")
    localai.reset()

    def slow(path, payload, timeout):
        raise TimeoutError("timed out")

    monkeypatch.setattr(localai, "_post", slow)
    assert localai.ask_json_unbudgeted("s", "u", Q.SCHEMA, slow_ok=True) is None and localai.enabled()
    assert localai.ask_json_unbudgeted("s", "u", Q.SCHEMA) is None and not localai.enabled()
    localai.reset()

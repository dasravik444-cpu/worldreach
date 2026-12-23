"""The agent team (shadow, preview only): its rules hold without any model."""
from types import SimpleNamespace

from worldreach.team import agents as A
from worldreach.team import evidence as EV
from worldreach.team import llm
from worldreach.team import site as SITE

LEAD = SimpleNamespace(business="Iron Temple Gym", category_label="Gym", website="")
FACT = {"fact": "family-run since 1987 in Brooklyn", "quote": "We have been a family-run gym in Brooklyn since 1987."}
FOOT = "Aurenflow\nNot interested? Reply \"no\"."


def no_model(*a, **k):
    return {"unsupported_claim": False}


def test_a_supported_opening_passes(monkeypatch):
    monkeypatch.setattr(llm, "local", no_model)
    op = "I came across Iron Temple Gym and saw it has been a family-run gym in Brooklyn since 1987."
    r = A.check(LEAD, FACT, op, op + "\n\n" + FOOT, FOOT, lambda b: [])
    assert r["ok"], r


def test_a_made_up_number_or_promise_fails(monkeypatch):
    monkeypatch.setattr(llm, "local", no_model)
    for op in ("I saw Iron Temple Gym has served Brooklyn families for 40 years since 1987.",
               "Iron Temple Gym is the best in Brooklyn, and we guarantee to double your members.",
               "Have you thought about how Iron Temple Gym could grow? Visit www.example.com today."):
        r = A.check(LEAD, FACT, op, op, FOOT, lambda b: [])
        assert not r["ok"], op


def test_the_second_reader_can_block(monkeypatch):
    monkeypatch.setattr(llm, "local", lambda *a, **k: {"unsupported_claim": True, "what": "invented award"})
    op = "I came across Iron Temple Gym, a family-run gym in Brooklyn since 1987."
    assert not A.check(LEAD, FACT, op, op, FOOT, lambda b: [])["ok"]


def test_evidence_and_sentences():
    assert EV.supported("family-run since 1987", FACT["quote"])
    assert not EV.supported("family-run for 40 years", FACT["quote"])
    text = SITE.text_of("<html><script>x()</script><p>We have been a family-run gym in Brooklyn since 1987.</p>"
                        "<p>Home</p><footer>© 2026 All rights reserved by the gym team here</footer></html>")
    assert SITE.sentences(text) == [FACT["quote"]]


def test_the_writer_falls_back_to_the_laptop_model(monkeypatch):
    def refuse(*a, **k):
        raise llm.ModelError("Gemini: HTTP 403 free tier is not available")
    monkeypatch.setattr(llm, "gemini", refuse)
    monkeypatch.setattr(llm, "local", lambda *a, **k: {"opening": "A family-run gym in Brooklyn since 1987."})
    w = A.write(LEAD, FACT, "I came across Iron Temple Gym.")
    assert w["opening"] and w["by"] == llm.local_model() and "stood in" in w["why"]


def test_a_chain_is_dropped_by_the_rules():
    q = A.qualify(LEAD, [("https://x", "Find a location near you. Over 300 locations nationwide.")])
    assert q["keep"] is False


def test_reviews_fragments_and_invented_words_never_pass(monkeypatch):
    text = SITE.text_of("<p>I've been going to Daria for roughly six years and she is wonderful.</p>"
                        "<p>Founder · Colorist Rachel on Instagram and more here</p>"
                        "<p>Daria opened her massage studio in Astoria in 2015.</p>")
    assert SITE.sentences(text) == ["Daria opened her massage studio in Astoria in 2015."]
    monkeypatch.setattr(llm, "local", no_model)
    fact = {"fact": "7 years later", "quote": "7 years later, I had to name my company."}
    op = "I saw that Roundhead Wellness has been running online ads for seven years."
    assert not A.check(SimpleNamespace(business="Roundhead Wellness", category_label="Spa"), fact, op, op, FOOT,
                       lambda b: [])["ok"]
    review = {"fact": "going to Daria for six years", "quote": "I've been going to Daria for six years."}
    op = "I've been going to Daria for six years and she helps me stay active."
    assert not A.check(SimpleNamespace(business="Daria Massage", category_label="Spa"), review, op, op, FOOT,
                       lambda b: [])["ok"]


def test_their_we_or_a_street_address_in_the_opening_fails(monkeypatch):
    """Seen live on 23 Dec 2026: both passed the checker before."""
    monkeypatch.setattr(llm, "local", no_model)
    lead = SimpleNamespace(business="Family Wireless", category_label="Phone repair", website="")
    for op, quote in (
            ("Your website says we understand insurance agencies because that’s how we started.",
             "We understand insurance agencies because that’s how we started."),
            ("I noticed your website mentions Family Wireless has repaired phones at 6102 Samuell Blvd #104, Dallas, "
             "TX 75228 since 2015.", "Family Wireless has repaired phones at 6102 Samuell Blvd #104, Dallas, TX 75228 "
             "since 2015.")):
        fact = {"fact": quote, "quote": quote}
        r = A.check(lead, fact, op, op, FOOT, lambda b: [])
        assert not r["ok"], op
    ok = "I noticed your website says Family Wireless has repaired phones in Dallas since 2015."
    fact = {"fact": "repaired phones in Dallas since 2015", "quote": "Family Wireless has repaired phones in Dallas since 2015."}
    assert A.check(lead, fact, ok, ok, FOOT, lambda b: [])["ok"]

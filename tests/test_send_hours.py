"""The owner, 18 Dec 2026: every e-mail goes out between 9 AM and 5 PM at the business, in its own time zone (worked out
from its city, India time converted, summer time included); one due outside those hours waits for the next ones."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from outreach_helpers import Clock, FakeMailbox, box, engine, make_leads

from worldreach.outreach import config as C
from worldreach.outreach.store import Store

IST = ZoneInfo("Asia/Kolkata")


def ist(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp()


def open_at(tmp_path, tz: str, when_ist: str) -> bool:
    clock = Clock()
    eng = engine(Store(str(tmp_path / "o.sqlite")), clock, [box(1)], {}, leads=[])
    lead = make_leads(1, prefix="X", tz=tz)[0]
    return eng._open_for(lead, ist(when_ist))


def test_the_window_is_9_to_5_in_the_settings_and_the_defaults():
    assert (C.DEFAULTS["email"]["window_start"], C.DEFAULTS["email"]["window_end"]) == ("09:00", "17:00")
    o = C.load(settings={})
    assert (o["email"]["window_start"], o["email"]["window_end"]) == ("09:00", "17:00")
    assert o["email"]["days"] == ["mon", "tue", "wed", "thu", "fri"]


def test_new_york_in_winter_is_19_30_to_03_30_india_time(tmp_path):
    ny = "America/New_York"                                   # Fri 18 Dec 2026, New York on standard time (UTC-5)
    assert not open_at(tmp_path, ny, "2026-12-18 19:29")      # 08:59 in New York
    assert open_at(tmp_path, ny, "2026-12-18 19:30")          # 09:00
    assert open_at(tmp_path, ny, "2026-12-19 03:29")          # Saturday in India, still Friday 16:59 in New York
    assert not open_at(tmp_path, ny, "2026-12-19 03:30")      # 17:00
    assert not open_at(tmp_path, ny, "2026-12-19 20:00")      # Saturday 09:30 in New York: weekend


def test_summer_time_moves_the_india_hours_by_itself(tmp_path):
    ny, london = "America/New_York", "Europe/London"
    # The US moves its clocks on Sunday 14 March 2027, the UK on Sunday 28 March 2027.
    assert not open_at(tmp_path, ny, "2027-03-12 19:00")      # Friday 08:30 EST: closed
    assert open_at(tmp_path, ny, "2027-03-15 19:00")          # Monday 09:30 EDT: open at the same India time
    assert not open_at(tmp_path, ny, "2027-03-16 02:45")      # 17:15 EDT
    assert not open_at(tmp_path, london, "2027-03-26 13:45")  # Friday 08:15 GMT
    assert open_at(tmp_path, london, "2027-03-29 13:45")      # Monday 09:15 BST
    assert not open_at(tmp_path, london, "2027-03-29 21:30")  # 17:00 BST


def test_west_coast_and_half_hour_zones(tmp_path):
    assert not open_at(tmp_path, "America/Los_Angeles", "2026-12-18 22:29")   # 08:59 in Los Angeles
    assert open_at(tmp_path, "America/Los_Angeles", "2026-12-18 22:30")
    assert open_at(tmp_path, "America/Los_Angeles", "2026-12-19 06:29")       # still Friday 16:59 there
    assert not open_at(tmp_path, "America/Los_Angeles", "2026-12-19 06:30")
    assert open_at(tmp_path, "America/St_Johns", "2026-12-18 18:00")          # 09:00 in Newfoundland (UTC-3:30)
    assert not open_at(tmp_path, "America/St_Johns", "2026-12-18 17:59")
    assert open_at(tmp_path, "America/Regina", "2026-12-18 20:30")            # 09:00, no summer time
    assert open_at(tmp_path, "America/Regina", "2027-07-16 20:30")            # still 09:00 in July


def test_a_day_of_hourly_runs_sends_only_in_each_business_s_hours_and_follow_ups_wait(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    zones = {"nyc": "America/New_York", "lax": "America/Los_Angeles", "lon": "Europe/London"}
    leads = [ld for p, tz in zones.items() for ld in make_leads(15, prefix=p.upper(), tz=tz)]
    # The tablet's runs at :35 India time, every hour, Monday 14 to Saturday 26 December (day 4 follow-ups included)
    t = ist("2026-12-14 00:35")
    while t < ist("2026-12-27 00:00"):
        clock.t = t
        engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
        t += 3600
    assert mb.sent
    seen = set()
    for when, msg in mb.sent:
        local = datetime.fromtimestamp(when, ZoneInfo(zones[str(msg["To"]).split("@")[1][:3]]))
        assert local.weekday() < 5, local
        assert 9 * 60 <= local.hour * 60 + local.minute < 17 * 60, local
        seen.add(str(msg["To"]))
    assert len(mb.sent) > len(seen)                            # follow-ups went out too, inside the hours as well

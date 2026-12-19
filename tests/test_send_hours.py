"""When e-mails go out, in each business's own time zone (worked out from its city, India time converted, summer time
included). The owner, 18 Dec 2026: 9 AM to 5 PM at the business. The owner, 19 Dec 2026: most of the day's e-mails
(core_share, about 72%) in that 9-to-5, follow-ups and what is left over in the hours just around it (7:00-9:00 and
17:00-20:00), never at night or on its days off; the day's totals stay the same."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from outreach_helpers import Clock, FakeMailbox, box, engine, make_leads

from worldreach.outreach import config as C
from worldreach.outreach.store import Store

IST = ZoneInfo("Asia/Kolkata")


def ist(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp()


def phase(tmp_path, tz: str, when_ist: str) -> str:
    eng = engine(Store(str(tmp_path / "o.sqlite")), Clock(), [box(1)], {}, leads=[])
    return eng._phase_at(tz, "", ist(when_ist))


def test_the_hours_in_the_settings_and_the_defaults():
    for e in (C.DEFAULTS["email"], C.load(settings={})["email"]):
        assert (e["window_start"], e["window_end"], e["edge_start"], e["edge_end"]) == ("09:00", "17:00", "07:00", "20:00")
        assert e["core_share"] == 0.72
    assert C.load(settings={})["email"]["days"] == ["mon", "tue", "wed", "thu", "fri"]
    # 8 hours inside and 5 around: an hour around counts so much less that the whole day sends 72% inside
    w = C.edge_weight(C.DEFAULTS["email"])
    assert abs(8 / (8 + 5 * w) - 0.72) < 1e-9
    assert C.edge_weight({**C.DEFAULTS["email"], "core_share": 1.0}) == 0.0


def test_new_york_in_winter_in_india_time(tmp_path):
    ny = "America/New_York"                                       # Fri 18 Dec 2026, standard time (UTC-5)
    assert phase(tmp_path, ny, "2026-12-18 17:29") == ""          # 06:59 in New York
    assert phase(tmp_path, ny, "2026-12-18 17:30") == "edge"      # 07:00
    assert phase(tmp_path, ny, "2026-12-18 19:30") == "core"      # 09:00
    assert phase(tmp_path, ny, "2026-12-19 03:29") == "core"      # Saturday in India, still Friday 16:59 there
    assert phase(tmp_path, ny, "2026-12-19 03:30") == "edge"      # 17:00
    assert phase(tmp_path, ny, "2026-12-19 06:29") == "edge"      # 19:59
    assert phase(tmp_path, ny, "2026-12-19 06:30") == ""          # 20:00: night
    assert phase(tmp_path, ny, "2026-12-19 20:00") == ""          # Saturday 09:30 there: weekend


def test_summer_time_moves_the_india_hours_by_itself(tmp_path):
    ny, london = "America/New_York", "Europe/London"
    # The US moves its clocks on Sunday 14 March 2027, the UK on Sunday 28 March 2027.
    assert phase(tmp_path, ny, "2027-03-12 19:00") == "edge"      # Friday 08:30 EST
    assert phase(tmp_path, ny, "2027-03-15 19:00") == "core"      # Monday 09:30 EDT, same India time
    assert phase(tmp_path, london, "2027-03-26 13:45") == "edge"  # Friday 08:15 GMT
    assert phase(tmp_path, london, "2027-03-29 13:45") == "core"  # Monday 09:15 BST
    assert phase(tmp_path, london, "2027-03-30 00:29") == "edge"  # Monday 19:59 BST
    assert phase(tmp_path, london, "2027-03-30 00:30") == ""      # Monday 20:00 BST: night


def test_west_coast_and_half_hour_zones(tmp_path):
    assert phase(tmp_path, "America/Los_Angeles", "2026-12-18 22:29") == "edge"    # 08:59
    assert phase(tmp_path, "America/Los_Angeles", "2026-12-18 22:30") == "core"    # 09:00
    assert phase(tmp_path, "America/Los_Angeles", "2026-12-19 06:30") == "edge"    # Friday 17:00 there
    assert phase(tmp_path, "America/St_Johns", "2026-12-18 18:00") == "core"       # 09:00 in Newfoundland (UTC-3:30)
    assert phase(tmp_path, "America/St_Johns", "2026-12-18 17:59") == "edge"
    assert phase(tmp_path, "America/St_Johns", "2026-12-18 15:59") == ""           # 06:59
    assert phase(tmp_path, "America/Regina", "2027-07-16 20:30") == "core"         # 09:00, no summer time


def run_two_weeks(tmp_path, zones: dict, per_zone: int = 40):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = [ld for p, tz in zones.items() for ld in make_leads(per_zone, prefix=p.upper(), tz=tz)]
    t = ist("2026-12-14 00:35")                                   # the tablet's runs at :35 India time, every hour
    while t < ist("2026-12-27 00:00"):
        clock.t = t
        engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
        t += 3600
    out = []
    for when, msg in mb.sent:
        to = str(msg["To"])
        local = datetime.fromtimestamp(when, ZoneInfo(zones[to.split("@")[1][:3]]))
        out.append((local, to, bool(msg.get("In-Reply-To"))))
    return out


def test_two_weeks_of_hourly_runs_most_in_the_9_to_5_the_rest_just_around_it(tmp_path):
    sent = run_two_weeks(tmp_path, {"nyc": "America/New_York", "lax": "America/Los_Angeles", "lon": "Europe/London"})
    assert sent
    core = 0
    for local, _to, _fu in sent:
        assert local.weekday() < 5, local                                         # never on their weekend
        m = local.hour * 60 + local.minute
        assert 7 * 60 <= m < 20 * 60, local                                       # never at night
        core += 9 * 60 <= m < 17 * 60
    assert 0.6 <= core / len(sent) <= 0.85, core / len(sent)                     # about 72% in the 9-to-5
    assert len(sent) > len({to for _, to, _ in sent})                            # follow-ups went out too


def test_one_city_gets_about_72_percent_in_its_9_to_5_and_the_day_s_total_is_unchanged(tmp_path):
    sent = run_two_weeks(tmp_path, {"nyc": "America/New_York"}, per_zone=600)
    per_day: dict = {}
    for local, _to, _fu in sent:
        d = per_day.setdefault(local.date(), [0, 0])
        d[0] += 1
        d[1] += 9 <= local.hour < 17
    totals = [v[0] for _, v in sorted(per_day.items())]
    assert totals[:3] == [50, 100, 200]                                           # the warm-up, as before
    share = sum(v[1] for v in per_day.values()) / sum(totals)
    assert 0.65 <= share <= 0.8, share

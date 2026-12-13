from datetime import datetime, timedelta

import pytest

from sgtransit.config import DEFAULTS, SGT
from sgtransit.engine import (
    is_internal_rail_walk,
    is_sheltered_walk,
    plan_trip,
    route_score,
    select_bus_window,
    simulate,
    transfer_kinds,
    weighted_transfers,
)

NOW = datetime(2026, 6, 1, 8, 0, tzinfo=SGT)
CFG = {**DEFAULTS, "walk_speed": 1.0}


def leg(mode, **kw):
    base = {
        "mode": mode,
        "title": mode,
        "subtitle": "",
        "route": "",
        "from_name": "A",
        "to_name": "B",
        "from_ll": "",
        "to_ll": "",
        "stop_code": "",
        "to_stop_code": "",
        "dist_m": 300,
        "num_stops": 0,
        "stops": [],
        "duration": 5,
        "wait": 0,
        "headway": 0,
        "entry_buf": 0,
        "exit_buf": 0,
        "geom": "",
        "use_bike": False,
        "picked_eta": None,
    }
    base.update(kw)
    return base


def arrivals(*mins_from_now, now=NOW):
    return [{"eta": now + timedelta(minutes=m), "load": "SEA", "type": "SD", "wab": False} for m in mins_from_now]


def fake_lookup(arr):
    return lambda stop, svc: (arr, None)


BUS_TRIP = [
    leg("WALK", duration=5, to_name="Stop"),
    leg("BUS", route="174", stop_code="12345", duration=20, headway=10, from_name="Stop", to_name="Stn"),
    leg("WALK", duration=5, from_name="Stn"),
]


# ------------------------------------------------------------------ bus window
def test_window_picks_likely_and_next():
    arr = arrivals(3, 13, 23)
    window, all_before = select_bus_window(arr, NOW + timedelta(minutes=5))
    roles = [w["role"] for w in window]
    assert any("Earlier" in r for r in roles) and any("Likely" in r for r in roles)
    likely = next(w for w in window if w["is_likely"])
    assert likely["bus"]["eta"] == NOW + timedelta(minutes=13)
    assert not all_before


def test_window_projects_beyond_live_buses_using_headway():
    arr = arrivals(3, 13, 23)
    window, all_before = select_bus_window(arr, NOW + timedelta(minutes=50))
    likely = next(w for w in window if w["is_likely"])
    assert likely["bus"]["est"] is True
    assert likely["bus"]["eta"] >= NOW + timedelta(minutes=50) - timedelta(seconds=30)
    assert all_before


def test_window_empty_is_safe():
    assert select_bus_window([], NOW) == ([], False)


# -------------------------------------------------------------------- simulate
def test_simulate_live_bus_sets_wait_and_slack():
    p = simulate(BUS_TRIP, NOW, CFG, live=True, lookup=fake_lookup(arrivals(12, 22, 32)))
    # leave 08:00 → at stop 08:05 → bus 08:12 → 7 min wait → ride 20 → walk 5
    assert p["wait"] == 7
    assert p["total"] == 5 + 7 + 20 + 5
    assert p["slack"]["mins"] == 7
    assert p["slack"]["leave_by"] == NOW + timedelta(minutes=7)


def test_simulate_falls_back_to_static_wait_without_live_data():
    trip = [dict(x) for x in BUS_TRIP]
    trip[1]["wait"] = 4
    p = simulate(trip, NOW, CFG, live=False, lookup=fake_lookup(arrivals(12)))
    assert p["wait"] == 4 and p["slack"] is None


def test_lookup_failure_degrades_to_static_wait():
    trip = [dict(x) for x in BUS_TRIP]
    trip[1]["wait"] = 6
    p = simulate(trip, NOW, CFG, live=True, lookup=lambda *_: (None, "LTA down"))
    assert p["wait"] == 6


def test_picked_bus_is_absolute_and_overrides_live():
    trip = [dict(x) for x in BUS_TRIP]
    trip[1]["picked_eta"] = (NOW + timedelta(minutes=22)).isoformat()
    p = simulate(trip, NOW, CFG, live=True, lookup=fake_lookup(arrivals(12, 22, 32)))
    assert p["wait"] == 17  # 08:05 → 08:22


def test_walk_speed_scales_walk_legs_only():
    fast = simulate(BUS_TRIP, NOW, {**CFG, "walk_speed": 1.25}, live=False)
    slow = simulate(BUS_TRIP, NOW, {**CFG, "walk_speed": 0.75}, live=False)
    assert fast["total"] < slow["total"]


def test_bike_replaces_walk_time():
    trip = [dict(x) for x in BUS_TRIP]
    trip[0] = {**trip[0], "duration": 20, "dist_m": 1500, "use_bike": True}
    walking = simulate([{**trip[0], "use_bike": False}, *trip[1:]], NOW, CFG, live=False)
    biking = simulate(trip, NOW, CFG, live=False)
    assert biking["total"] < walking["total"]
    assert any(b.get("display_mode") == "BIKE" for b in biking["blocks"])


RAIL_TRIP = [
    leg("WALK", duration=4, to_name="Bugis MRT"),
    leg("SUBWAY", route="EW", from_name="Bugis MRT", to_name="Paya Lebar MRT", duration=6, entry_buf=3, exit_buf=2),
    leg("SUBWAY", route="CC", from_name="Paya Lebar MRT", to_name="Serangoon MRT", duration=8, entry_buf=3, exit_buf=2),
    leg("WALK", duration=3, from_name="Serangoon MRT"),
]


def test_station_buffers_toggle():
    on = simulate(RAIL_TRIP, NOW, CFG, live=False)
    off = simulate(RAIL_TRIP, NOW, {**CFG, "use_station_buffers": False}, live=False)
    assert on["total"] > off["total"]
    titles = [b["title"] for b in on["blocks"] if b["type"] == "connector"]
    assert any(t.startswith("Enter Bugis") for t in titles)
    assert any(t.startswith("Interchange at Paya Lebar") for t in titles)
    assert any(t.startswith("Exit Serangoon") for t in titles)
    assert not any(t.startswith("Exit Paya Lebar") for t in titles)  # no street exit mid-journey


def test_internal_rail_walk_detection():
    legs = [leg("SUBWAY", to_name="X"), leg("WALK", dist_m=90), leg("SUBWAY", from_name="X")]
    assert is_internal_rail_walk(legs, 1)
    legs[1]["dist_m"] = 900
    legs[2]["from_name"] = "Elsewhere"
    assert not is_internal_rail_walk(legs, 1)


def test_calibration_restarts_from_current_stop():
    cal = {"leg_idx": 1, "rem_min": 9, "stop_name": "Mid Stop", "cal_dt": (NOW + timedelta(minutes=10)).isoformat()}
    p = simulate(BUS_TRIP, None, CFG, live=True, cal=cal, lookup=fake_lookup([]))
    assert p["start"] == NOW + timedelta(minutes=10)
    assert p["total"] == 9 + 5  # remaining ride + final walk


def test_safety_buffer_is_added():
    base = simulate(BUS_TRIP, NOW, CFG, live=False)
    buf = simulate(BUS_TRIP, NOW, {**CFG, "extra_buffer": 7}, live=False)
    assert buf["total"] == base["total"] + 7


# ----------------------------------------------------------------------- plan
@pytest.mark.parametrize("target_min", [40, 55, 63])
def test_arrive_by_finds_latest_departure_that_makes_target(target_min):
    ref = NOW + timedelta(minutes=target_min)
    lookup = fake_lookup(arrivals(12, 22, 32))
    p = plan_trip(BUS_TRIP, CFG, ref, "arr", NOW, lookup=lookup)
    assert p["arrive"] <= ref
    later = simulate(BUS_TRIP, p["start"] + timedelta(minutes=1), CFG, live=True, lookup=lookup)
    assert later["arrive"] > ref, "departing a minute later should miss the target"


def test_arrive_by_unreachable_is_flagged_late():
    p = plan_trip(BUS_TRIP, CFG, NOW + timedelta(minutes=20), "arr", NOW, lookup=fake_lookup(arrivals(12)))
    assert p["late"] is True and p["arrive"] > NOW + timedelta(minutes=20)


def test_future_trip_does_not_use_live_data():
    called = []

    def lookup(*a):
        called.append(a)
        return arrivals(1), None

    ref = NOW + timedelta(hours=5)
    p = plan_trip(BUS_TRIP, CFG, ref, "dep", NOW, lookup=lookup)
    assert not p["live"] and not called


# -------------------------------------------------------------------- ranking
def test_transfers_are_penalised_but_not_in_displayed_time():
    two = [leg("BUS", route="1"), leg("SUBWAY", route="EW")]
    assert weighted_transfers(two) == (1.0, 1)
    assert weighted_transfers([leg("BUS", route="1")]) == (0.0, 0)
    p = {"total": 30}
    score, n = route_score(p, two, {**CFG, "hassle_weight": 1.0})
    assert score > 30 and n == 1
    assert route_score(p, two, {**CFG, "hassle_weight": 0.0})[0] == 30


def _walk_trip(walk_kw):
    return [
        leg("WALK", duration=10, from_name="Home", to_name="Bus Stop", **walk_kw),
        leg("SUBWAY", route="EW", from_name="Bugis MRT", to_name="Paya Lebar MRT", duration=6),
    ]


def test_rain_mode_penalises_outdoor_walking_only_when_on():
    legs = _walk_trip({})
    p = simulate(legs, NOW, CFG, live=False)
    assert p["exposed_walk"] == 10
    dry = route_score(p, legs, CFG)[0]
    wet = route_score(p, legs, {**CFG, "rain_mode": True})[0]
    assert wet > dry


def test_sheltered_walks_are_not_penalised():
    covered = _walk_trip({"sheltered": True})
    p = simulate(covered, NOW, CFG, live=False)
    assert p["exposed_walk"] == 0
    assert route_score(p, covered, {**CFG, "rain_mode": True})[0] == route_score(p, covered, CFG)[0]


def test_station_to_station_link_counts_as_sheltered():
    legs = [
        leg("WALK", duration=4, from_name="City Hall MRT", to_name="Raffles City Mall"),
        leg("BUS", route="36", duration=5),
    ]
    assert is_sheltered_walk(legs, 0)
    assert simulate(legs, NOW, CFG, live=False)["exposed_walk"] == 0


def test_rain_mode_prefers_less_walking_route():
    long_walk = [leg("WALK", duration=12, to_name="Stop A"), leg("BUS", route="1", duration=5)]
    short_walk = [leg("WALK", duration=2, to_name="Stop B"), leg("BUS", route="2", duration=18)]
    rain = {**CFG, "rain_mode": True}
    s = lambda legs, c: route_score(simulate(legs, NOW, c, live=False), legs, c)[0]  # noqa: E731
    assert s(long_walk, CFG) < s(short_walk, CFG)  # dry: faster wins
    assert s(short_walk, rain) < s(long_walk, rain)  # rain: less walking wins


def _two_leg(second_mode):
    return [leg("SUBWAY", route="EW", duration=10), leg(second_mode, route="X", duration=10)]


def test_transfer_kinds():
    assert transfer_kinds(_two_leg("SUBWAY")) == ["rail"]
    assert transfer_kinds(_two_leg("BUS")) == ["mixed"]
    assert transfer_kinds([leg("BUS"), leg("BUS")]) == ["bus"]


def _score(legs, pref, extra=0):
    p = {"total": 30 + extra}  # fixed time, so only the change-type preference differs
    return route_score(p, legs, {**CFG, "transfer_pref": pref, "hassle_weight": 0.0})[0]


def test_transfer_pref_breaks_ties_within_7_minutes_only():
    mrt, mixed = _two_leg("SUBWAY"), _two_leg("BUS")
    assert _score(mrt, "none") == _score(mixed, "none")  # no preference: equal
    # prefer MRT<->MRT: the mixed route loses a tie, and loses even if 7 min faster ...
    assert _score(mrt, "mrt_mrt") < _score(mixed, "mrt_mrt")
    assert _score(mrt, "mrt_mrt", extra=7) < _score(mixed, "mrt_mrt")
    # ... but not if the MRT route is 8 min slower
    assert _score(mrt, "mrt_mrt", extra=8) > _score(mixed, "mrt_mrt")
    # vice versa
    assert _score(mixed, "mrt_bus") < _score(mrt, "mrt_bus")
    assert _score(mixed, "mrt_bus", extra=8) > _score(mrt, "mrt_bus")


def test_rail_entry_buffer_is_absorbed_by_timetable_wait():
    """OneMap's rail wait already includes time you'd spend walking to the platform."""

    def trip(wait):
        return [
            leg("WALK", duration=4, to_name="Bugis MRT"),
            leg(
                "SUBWAY",
                route="EW",
                from_name="Bugis MRT",
                to_name="Paya Lebar MRT",
                duration=6,
                wait=wait,
                entry_buf=3,
            ),
        ]

    cfg = {**CFG, "use_station_buffers": True}
    # wait 5 >= buffer 3: arrival = walk 4 + 5 (3 buffer + 2 wait) + ride 6, not 4+3+5+6
    assert simulate(trip(5), NOW, cfg, live=False)["total"] == 4 + 5 + 6
    # wait 1 < buffer 3: the buffer dominates; never earlier than the buffer
    assert simulate(trip(1), NOW, cfg, live=False)["total"] == 4 + 3 + 6
    assert simulate(trip(5), NOW, cfg, live=False)["wait"] == 2


def test_naive_picked_eta_and_calibration_do_not_crash():
    pick = BUS_TRIP[0:1] + [{**BUS_TRIP[1], "picked_eta": "2026-06-01T08:10:00"}] + BUS_TRIP[2:]
    p = simulate(pick, NOW, CFG, live=False)
    assert p["arrive"].tzinfo is not None
    cal = {"leg_idx": 1, "cal_dt": "2026-06-01T08:02:00", "rem_min": 6, "stop_name": "X", "route": "1", "mode": "BUS"}
    assert simulate(BUS_TRIP, None, CFG, live=True, cal=cal, lookup=fake_lookup([]))["start"].hour == 8


def test_arrive_by_across_midnight_and_infeasible():
    from sgtransit.util import parse_hhmm, resolve_ref_dt

    now = datetime(2026, 6, 1, 23, 40, tzinfo=SGT)
    ref = resolve_ref_dt(parse_hhmm("00:30"), now)
    assert ref.date() > now.date()
    lookup = fake_lookup(arrivals(12, 22, 32, now=now))
    p = plan_trip(BUS_TRIP, CFG, ref, "arr", now, lookup=lookup)
    assert p["arrive"] <= ref and not p["late"]
    # a target nobody can make: flagged late, never an exception
    tight = plan_trip(BUS_TRIP, CFG, now + timedelta(minutes=10), "arr", now, lookup=lookup)
    assert tight["late"] and tight["arrive"] > now + timedelta(minutes=10)

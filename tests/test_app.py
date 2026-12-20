"""End-to-end smoke tests: the real app, driven headlessly, on bundled demo data."""

import os
import re

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.py")


@pytest.fixture(autouse=True)
def demo_env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setattr("sgtransit.state.SNAPSHOT_DIR", "/tmp/sg_transit_test", raising=False)


def fresh(**params):
    at = AppTest.from_file(APP, default_timeout=30)
    for k, v in params.items():
        at.query_params[k] = v
    return at.run()


def labels(at):
    return [b.label for b in at.button]


def test_home_screen_renders_without_errors():
    at = fresh()
    assert not at.exception
    assert [t.key for t in at.text_input] == ["origin_text", "dest_text", "via_text"]
    assert any("Home" in lb and "Work" in lb for lb in labels(at))  # one-tap quick trips


def test_search_flow_and_option_cards():
    at = fresh()
    at.text_input(key="origin_text").set_value("Tampines MRT").run()
    at.text_input(key="dest_text").set_value("Raffles Place MRT").run()
    find = next(b for b in at.button if "Find routes" in b.label)
    assert not find.disabled
    find.click().run()
    assert not at.exception
    trip = at.session_state["trip"]
    assert trip and len(trip["options"]) == 3
    assert sum("min**" in b.label for b in at.button) == 3
    assert any("hero" in m.value for m in at.markdown)


def test_quick_trip_and_return_trip():
    at = fresh()
    next(b for b in at.button if "Home" in b.label and "Work" in b.label).click().run()
    assert not at.exception and at.session_state["trip"]["origin_name"] == "Home"
    next(b for b in at.button if b.help == "Return trip, leaving now").click().run()
    assert not at.exception
    assert at.session_state["trip"]["origin_name"] == "Work" and at.session_state["trip"]["dest_name"] == "Home"


def test_switching_option_updates_selection():
    at = fresh(s="1.3526,103.9452", e="1.2840,103.8515", fn="Home", tn="Work")
    assert not at.exception and at.session_state["trip"]
    cards = [b for b in at.button if "min**" in b.label]
    cards[1].click().run()
    assert not at.exception and at.session_state["selected"] in (0, 1, 2)


def test_arrive_by_url_restores_mode():
    at = fresh(s="1.3526,103.9452", e="1.2840,103.8515", fn="Home", tn="Work", m="arr", t="23:30")
    assert not at.exception
    assert at.session_state["time_mode"] == "Arrive by" and at.session_state["trip"]


@pytest.mark.parametrize(
    "s,e",
    [
        ("evil", "1.28,103.85"),
        ("51.5,-0.12", "1.28,103.85"),  # London: outside Singapore
        ("1.3,103.8&injected=1", "1.28,103.85"),
    ],
)
def test_bad_url_coordinates_are_ignored_not_forwarded(s, e):
    at = fresh(s=s, e=e, fn="x", tn="y")
    assert not at.exception
    assert at.session_state["trip"] is None


def test_html_in_url_names_is_escaped():
    at = fresh(s="1.3526,103.9452", e="1.2840,103.8515", fn="<script>alert(1)</script>", tn="<img src=x onerror=1>")
    assert not at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "<script>alert" not in html and "<img src=x" not in html


def trip_at():
    return fresh(s="1.3526,103.9452", e="1.2840,103.8515", fn="Home", tn="Work")


def test_on_board_calibration():
    at = trip_at()
    next(b for b in at.button if b.label == "I'm here").click().run()
    assert not at.exception
    cal = at.session_state["calibration"]
    assert cal and cal["rem_min"] >= 0
    next(b for b in at.button if b.label == "Reset").click().run()
    assert not at.exception and at.session_state["calibration"] is None


def hero(at):
    """(arrival/leave-by clock, chip text) from the rendered hero card."""
    html = next(m.value for m in at.markdown if "class='hero'" in m.value)
    return (re.search(r"hero-big'>([^<]+)<", html).group(1), re.search(r"hero-chip[^>]*>([^<]+)<", html).group(1))


def selected_card_minutes(at):
    card = next(b for b in at.button if "min**" in b.label and b.proto.type == "primary")
    return int(card.label.split("**")[1].split(" min")[0])


def test_pace_changes_the_plan():
    at = trip_at()
    assert not at.exception
    before = hero(at)
    at.slider(key="walk_speed").set_value(0.7).run()  # slower walker -> later arrival
    assert not at.exception
    after = hero(at)
    assert after != before and int(after[1].split()[0]) > int(before[1].split()[0])


def test_tweaks_apply_in_the_same_run_as_the_edit():
    """Regression: the old code ranked options *before* the tweak widgets ran,
    so the option cards lagged one interaction behind."""
    at = trip_at()
    before = selected_card_minutes(at)
    at.number_input(key=f"ed_d_{at.session_state['route_ver']}_0").set_value(60).run()
    assert not at.exception
    assert selected_card_minutes(at) > before
    assert int(hero(at)[1].split()[0]) == selected_card_minutes(at)  # card and hero agree


def test_rain_mode_toggle_shows_outdoor_minutes():
    at = trip_at()
    assert not any("outdoors" in b.label for b in at.button)
    at.toggle(key="rain_mode").set_value(True).run()
    assert not at.exception
    assert any("outdoors" in b.label for b in at.button)


def _walk(dist, frm, to):
    return {"mode": "WALK", "dist_m": dist, "from_name": frm, "to_name": to, "duration": 2, "wait": 0}


def test_via_joins_legs_and_drops_station_stubs():
    from sgtransit import state

    a = [
        _walk(300, "Origin", "Upper Changi MRT"),
        {**_walk(0, "x", "Farrer Park MRT"), "mode": "SUBWAY"},
        _walk(60, "Farrer Park MRT", "Farrer Park MRT"),
    ]
    b = [_walk(80, "Origin", "Farrer Park MRT"), _walk(400, "Origin", "City Square Mall")]
    legs = state._join_legs(a, b, "Farrer Park MRT")
    assert [lg["mode"] for lg in legs] == ["WALK", "SUBWAY", "WALK"]  # both stubs gone
    assert legs[-1]["to_name"] == "City Square Mall"
    assert legs[-1]["from_name"] == "Farrer Park MRT"  # 'Origin' replaced by the via station


def test_via_options_chain_two_searches(monkeypatch):
    from datetime import datetime

    from sgtransit import clients, state
    from sgtransit.config import SGT

    seen = []

    def fake(start, end, ref, arrive_by, **kw):
        seen.append((start, end))
        mode = "SUBWAY" if end == "9,9" else "BUS"
        return [{"legs": [{"mode": mode, "duration": 600, "from": {"name": "A"}, "to": {"name": "B"}}]}]

    monkeypatch.setattr(clients, "fetch_routes", fake)
    via = {"LATITUDE": "9", "LONGITUDE": "9", "SEARCHVAL": "Farrer Park MRT"}
    out = state._via_options("1,1", "2,2", "City Square Mall", via, datetime(2026, 1, 1, 8, tzinfo=SGT), False, False)
    assert seen == [("1,1", "9,9"), ("9,9", "2,2")]
    assert [lg["mode"] for lg in out[0]["legs"]] == ["SUBWAY", "BUS"]


def test_share_summary_is_shown_for_the_trip():
    at = fresh()
    next(b for b in at.button if "Home" in b.label and "Work" in b.label).click().run()
    assert not at.exception
    assert any(c.value.startswith("Home → Work\nLeave ") and " · arrive " in c.value for c in at.code)


def _snapshot_for_trip():
    import json

    at = trip_at()
    sid = at.session_state["trip"]["sid"]
    path = os.path.join("/tmp/sg_transit_test", f"{sid}.json")
    with open(path, encoding="utf-8") as f:
        return sid, path, json.load(f)


@pytest.mark.parametrize(
    "patch",
    [
        {"cfg": {"walk_speed": 0, "bike_speed": "fast", "extra_buffer": 10**9, "rain_mode": "yes"}},
        {"time_mode": "Bogus"},
        {"selected": 10**6},
        {"calibration": {"leg_idx": 99, "cal_dt": "nope", "rem_min": 3}},
        {"active_legs": "garbage"},
    ],
)
def test_corrupt_snapshot_never_crashes_the_app(patch):
    import json

    sid, path, data = _snapshot_for_trip()
    data.update(patch)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    at = fresh(sid=sid)
    assert not at.exception
    assert at.session_state["walk_speed"] > 0
    assert at.session_state["time_mode"] in ("Now", "Leave at", "Arrive by")


@pytest.mark.parametrize("sid", ["../../etc/passwd", "abcdef12\n", "A" * 12, "a" * 500, ""])
def test_hostile_sid_is_ignored(sid):
    at = fresh(sid=sid, s="1.3526,103.9452", e="1.2840,103.8515")
    assert not at.exception


def test_same_origin_and_destination_via_url_shows_no_trip():
    at = fresh(s="1.3526,103.9452", e="1.35262,103.94521", fn="A", tn="B")
    assert not at.exception
    assert at.session_state["trip"] is None


def _hero_html(at):
    return next(m.value for m in at.markdown if "class='hero'" in m.value)


def test_arrive_by_leave_by_already_passed_leads_with_the_leave_now_outcome():
    from datetime import timedelta

    from sgtransit.util import now_sgt

    soon = (now_sgt() + timedelta(minutes=8)).strftime("%H:%M")  # far less than the ~45 min trip
    at = fresh(s="1.3526,103.9452", e="1.2840,103.8515", fn="Home", tn="Work", m="arr", t=soon)
    assert not at.exception
    html = _hero_html(at)
    assert "Earliest arrival" in html and "m late" in html and "Time passed" not in html
    assert any("any more" in w.value and "Leaving now" in w.value for w in at.warning)


def test_arrive_by_with_time_to_spare_leads_with_leave_by():
    from datetime import timedelta

    from sgtransit.util import now_sgt

    later = (now_sgt() + timedelta(minutes=150)).strftime("%H:%M")
    at = fresh(s="1.3526,103.9452", e="1.2840,103.8515", fn="Home", tn="Work", m="arr", t=later)
    assert not at.exception
    html = _hero_html(at)
    assert "Leave by" in html and "Leave earlier" in html


def test_unknown_place_says_what_to_try_next():
    at = fresh()
    at.text_input(key="origin_text").set_value("zzzz").run()
    assert not at.exception
    assert any("Nothing found for" in c.value and "postal code" in c.value for c in at.caption)


def test_toolbar_labels_describe_what_is_inside():
    at = trip_at()
    popovers = [p.proto.popover.label for p in at.get("popover")]
    assert popovers == ["On board", "Bike", "Settings", "Edit legs"]


def test_edit_search_with_a_trip_loaded_does_not_crash():
    """Regression: search panel and Settings both drew a `rain_mode` toggle."""
    at = trip_at()
    next(b for b in at.button if b.label == "Edit").click().run()
    assert not at.exception
    assert len([t for t in at.toggle if t.key == "rain_mode"]) == 1


def test_search_holds_the_loading_screen_briefly(monkeypatch):
    naps = []
    monkeypatch.setattr("time.sleep", naps.append)
    at = fresh()
    next(b for b in at.button if "Home" in b.label and "Work" in b.label).click().run()
    assert not at.exception and at.session_state["trip"]
    assert any(0 < n <= 0.9 for n in naps)

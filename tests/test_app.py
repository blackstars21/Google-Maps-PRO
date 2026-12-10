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
    assert [t.key for t in at.text_input] == ["origin_text", "dest_text"]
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
    return int(card.label.split(" min")[0].strip("*"))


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

from datetime import datetime

from sgtransit.config import SGT
from sgtransit.extras import service_warnings, summary_text


def dt(h, m):
    return datetime(2026, 5, 4, h, m, tzinfo=SGT)


LEGS = [
    {"mode": "WALK", "route": ""},
    {"mode": "SUBWAY", "route": "EWL"},
    {"mode": "SUBWAY", "route": "EWL"},
    {"mode": "BUS", "route": "190"},
]
PLAN = {"start": dt(8, 14), "arrive": dt(8, 51), "total": 37, "target": None, "blocks": []}


def test_summary_text():
    assert summary_text(PLAN, LEGS, "Home", "Work") == (
        "Home → Work\nLeave 08:14 · arrive 08:51 via EW → bus 190 (37 min)"
    )
    assert summary_text(PLAN, [LEGS[0]]).endswith("via walk (37 min)")
    assert "target 09:00" in summary_text({**PLAN, "target": dt(9, 0)}, LEGS, mode="arr")


def blk(mode, h, m, route="EWL", live=False):
    return {"type": "leg", "mode": mode, "route": route, "reach": dt(h, m), "bus": {"live": live}}


def test_daytime_has_no_warnings():
    assert service_warnings({"blocks": [blk("SUBWAY", 8, 0), blk("BUS", 9, 0, "190")]}) == []


def test_late_and_early_rail_warn():
    assert len(service_warnings({"blocks": [blk("SUBWAY", 23, 50)]})) == 1
    assert len(service_warnings({"blocks": [blk("SUBWAY", 5, 10)]})) == 1


def test_overnight_bus_warns_unless_live():
    assert len(service_warnings({"blocks": [blk("BUS", 2, 0, "190")]})) == 1
    assert service_warnings({"blocks": [blk("BUS", 2, 0, "190", live=True)]}) == []


def test_calibrated_and_connector_blocks_ignored():
    b = {**blk("SUBWAY", 23, 55), "is_cal": True}
    assert service_warnings({"blocks": [b, {"type": "connector"}]}) == []

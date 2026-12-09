import json
from datetime import datetime

from sgtransit import demo
from sgtransit.config import SGT
from sgtransit.parsing import parse_itinerary
from sgtransit.stations import clean_stop_name, line_code, lookup_station_buffer

NOW = datetime(2026, 6, 1, 8, 0, tzinfo=SGT)


def test_clean_stop_name():
    assert clean_stop_name("TAMPINES MRT STATION") == "Tampines MRT"
    assert clean_stop_name("PUNGGOL LRT STATION") == "Punggol LRT"
    assert clean_stop_name("BLK 123 OPP NUS") == "BLK 123 Opp NUS"
    assert clean_stop_name("ORIGIN") == "Origin"
    assert clean_stop_name(None) == ""


def test_line_code_and_buffers():
    assert line_code("ewl") == "EW" and line_code("NS12") == "NS"
    assert lookup_station_buffer("Dhoby Ghaut MRT", "SUBWAY") == 4
    assert lookup_station_buffer("Totally New MRT", "SUBWAY") == 2  # unknown → default
    assert lookup_station_buffer("Some LRT", "TRAM") == 1


def test_demo_itineraries_parse_and_serialise():
    its = demo.routes("1.3526,103.9452", "1.2840,103.8515", NOW, False)
    opts = [parse_itinerary(i, "Work") for i in its]
    assert len(opts) == 3 and all(o["legs"] for o in opts)
    json.dumps(opts)  # snapshots rely on this
    rail = next(lg for lg in opts[0]["legs"] if lg["mode"] == "SUBWAY")
    assert rail["entry_buf"] > 0 and rail["num_stops"] == 12 and rail["geom"]
    assert rail["stops"][-1]["rem_min"] == 0 and rail["stops"][0]["rem_min"] > 0
    assert opts[1]["fare"] == "1.52"
    assert opts[1]["legs"][-1]["to_name"] == "Work"  # destination label substituted


def test_stub_walks_into_same_station_are_dropped():
    raw = {
        "legs": [
            {
                "mode": "WALK",
                "distance": 40,
                "duration": 30,
                "from": {"name": "Origin"},
                "to": {"name": "A MRT STATION"},
            },
            {
                "mode": "SUBWAY",
                "routeShortName": "NS",
                "duration": 600,
                "startTime": 1000,
                "endTime": 601000,
                "from": {"name": "A MRT STATION"},
                "to": {"name": "B MRT STATION"},
            },
            {
                "mode": "WALK",
                "distance": 50,
                "duration": 40,
                "from": {"name": "B MRT STATION"},
                "to": {"name": "Destination"},
            },
        ]
    }
    legs = parse_itinerary(raw)["legs"]
    assert [lg["mode"] for lg in legs] == ["SUBWAY"]


def test_bad_fare_and_missing_fields_do_not_crash():
    out = parse_itinerary({"legs": [{"mode": "BUS", "duration": 60}], "fare": "n/a"})
    assert out["fare"] is None and out["legs"][0]["mode"] == "BUS"
    assert parse_itinerary({})["legs"] == []

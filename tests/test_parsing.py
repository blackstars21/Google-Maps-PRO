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


def test_parse_itinerary_survives_garbage_fields():
    """OneMap payloads are untrusted: wrong types / nulls / NaN must never raise."""
    import copy

    base = {
        "walkDistance": 300,
        "fare": "1.5",
        "legs": [
            {"mode": "WALK", "duration": 120, "distance": 100, "from": {"name": "Origin"}, "to": {"name": "Bugis MRT"}},
            {
                "mode": "SUBWAY",
                "routeShortName": "EW",
                "duration": 600,
                "startTime": 3000,
                "endTime": 9000,
                "from": {"name": "Bugis MRT", "stopCode": "EW12", "lat": 1.3, "lon": 103.8},
                "to": {"name": "X"},
                "intermediateStops": [{"name": "a", "arrival": 4000}],
            },
        ],
    }
    junk = [None, "", -5, "x", [], {}, float("nan"), float("inf"), True, 10**30]
    keys = [
        ("walkDistance",),
        ("legs",),
        ("legs", 0),
        ("legs", 0, "duration"),
        ("legs", 0, "distance"),
        ("legs", 0, "from"),
        ("legs", 1, "to"),
        ("legs", 1, "startTime"),
        ("legs", 1, "endTime"),
        ("legs", 1, "intermediateStops"),
        ("legs", 1, "from", "stopCode"),
        ("legs", 1, "from", "lat"),
        ("legs", 1, "intermediateStops", 0, "arrival"),
    ]
    for path in keys:
        for v in junk:
            d = copy.deepcopy(base)
            node = d
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = v
            out = parse_itinerary(d, "Dest")
            assert isinstance(out["legs"], list)
    for top in (None, [], "x", {"legs": None}, {"legs": [None, 1]}):
        assert parse_itinerary(top if isinstance(top, dict) else {"legs": top})["legs"] == []


def test_station_lookup_tolerates_code_suffixes():
    from sgtransit.stations import station_key

    assert station_key("Tampines MRT (EW1/DT32)") == "tampines mrt"
    assert station_key("BUGIS MRT STATION") == "bugis mrt"
    assert lookup_station_buffer("Bugis MRT (EW12/DT14)", "SUBWAY") == lookup_station_buffer("Bugis MRT", "SUBWAY") == 3
    assert lookup_station_buffer("Some LRT (BP1)", "TRAM") == 1

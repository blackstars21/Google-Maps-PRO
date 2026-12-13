from datetime import datetime, time

from sgtransit.config import SGT
from sgtransit.demo import encode_polyline
from sgtransit.util import (
    compute_cycle_minutes,
    decode_polyline,
    fmt_rel_mins,
    md_escape,
    parse_coord,
    parse_hhmm,
    resolve_ref_dt,
)


def test_polyline_roundtrip():
    pts = [(1.2840, 103.8515), (1.3000, 103.9000), (1.2999, 103.7001)]
    out = decode_polyline(encode_polyline(pts))
    assert [[round(lo, 5), round(la, 5)] for lo, la in out] == [[lo, la] for la, lo in pts]


def test_polyline_truncated_input_does_not_crash():
    assert decode_polyline("_p~iF~ps|U_ulL") is not None
    assert decode_polyline("") == []


def test_parse_coord_validates_bbox():
    assert parse_coord("1.3521, 103.8198") == (1.3521, 103.8198)
    assert parse_coord("51.5,-0.12") is None  # London
    assert parse_coord("1.3521") is None
    assert parse_coord("1.3;103.8&x=1") is None  # injection-ish junk
    assert parse_coord(None) is None


def test_parse_hhmm():
    assert parse_hhmm("08:05") == time(8, 5)
    assert parse_hhmm("25:99") is None
    assert parse_hhmm("nope") is None


def test_resolve_ref_dt_rolls_to_tomorrow():
    now = datetime(2026, 1, 1, 23, 40, tzinfo=SGT)
    assert resolve_ref_dt(time(0, 30), now).day == 2  # arrive by 00:30 → tomorrow
    assert resolve_ref_dt(time(23, 50), now).day == 1
    assert resolve_ref_dt(time(21, 0), now).day == 1  # recent past stays today


def test_md_escape_blocks_latex_and_markdown():
    assert md_escape("$5 *sale* [x](y)") == r"\$5 \*sale\* \[x\]\(y\)"


def test_fmt_rel_mins():
    assert fmt_rel_mins(0) == "now"
    assert fmt_rel_mins(7) == "in 7m"
    assert fmt_rel_mins(120) == "in 2h"
    assert fmt_rel_mins(135) == "in 2h 15m"


def test_cycle_minutes_monotonic():
    assert compute_cycle_minutes(0, 12, 2) == 1
    assert compute_cycle_minutes(2000, 12, 2) > compute_cycle_minutes(1000, 12, 2)
    assert compute_cycle_minutes(1000, 20, 2) < compute_cycle_minutes(1000, 8, 2)


def test_redact_removes_configured_secrets(monkeypatch):
    from sgtransit.util import redact

    monkeypatch.setenv("LTA_ACCOUNT_KEY", "SUPERSECRETKEY123")
    monkeypatch.setenv("ONEMAP_PASSWORD", "hunter2-pass")
    out = redact("boom SUPERSECRETKEY123 and hunter2-pass " + "x" * 1000)
    assert "SUPERSECRETKEY123" not in out and "hunter2-pass" not in out
    assert len(out) <= 300


def test_distance_m():
    from sgtransit.util import distance_m

    assert distance_m((1.3, 103.8), (1.3, 103.8)) == 0
    assert 110_000 < distance_m((1.0, 103.8), (2.0, 103.8)) < 112_000


def test_parse_dt_sgt_treats_naive_as_singapore_time():
    from sgtransit.util import parse_dt_sgt

    naive = parse_dt_sgt("2026-06-01T08:00:00")
    assert naive.utcoffset().total_seconds() == 8 * 3600 and naive.hour == 8
    assert parse_dt_sgt("2026-06-01T00:00:00+00:00").hour == 8
    assert parse_dt_sgt("2026-06-01T00:00:00Z").hour == 8

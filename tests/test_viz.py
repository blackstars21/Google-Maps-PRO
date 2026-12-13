import pytest

from sgtransit.ui.viz import MIN_PCT, axis_positions, bar_segments, solve_widths


def test_widths_sum_to_100_and_respect_floor():
    w = solve_widths([5, 1, 27, 1, 3, 1])
    assert sum(w) == pytest.approx(100)
    assert min(w) >= MIN_PCT - 1e-6
    assert w[2] == max(w)


def test_proportional_when_nothing_is_tiny():
    assert solve_widths([10, 30]) == pytest.approx([25, 75])


def test_order_of_size_is_preserved():
    w = solve_widths([2, 8, 30, 1])
    assert w[2] > w[1] > w[0] >= w[3]


def test_degenerate_inputs():
    assert solve_widths([]) == []
    assert solve_widths([0, 0]) == [50, 50]
    assert sum(solve_widths([1] * 40)) == pytest.approx(100)


def test_bar_segments_skip_zero_and_flag_label_fit():
    blocks = [
        {"type": "leg", "duration": 5, "color": "#111", "mode": "WALK", "display_mode": "WALK", "route": ""},
        {"type": "connector", "duration": 0, "color": "#222", "kind": "move"},
        {"type": "connector", "duration": 3, "color": "#333", "kind": "wait"},
        {"type": "leg", "duration": 30, "color": "#444", "mode": "SUBWAY", "display_mode": "SUBWAY", "route": "EW"},
    ]
    segs = bar_segments(blocks)
    assert [s["kind"] for s in segs] == ["leg", "wait", "leg"]
    assert sum(s["pct"] for s in segs) == pytest.approx(100, abs=0.01)
    assert segs[2]["fits"] and not segs[1]["fits"]


def test_axis_positions_never_overlap_and_keep_order():
    pos = axis_positions([0, 1, 2, 30])
    assert pos == sorted(pos)
    assert all(b - a >= 9 - 1e-6 for a, b in zip(pos, pos[1:], strict=False))
    assert pos[0] == 0 and axis_positions([]) == [] and axis_positions([5]) == [0]

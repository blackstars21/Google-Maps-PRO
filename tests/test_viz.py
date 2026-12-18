import pytest

from sgtransit.ui.viz import MIN_PCT, axis_positions, bar_segments, fit_zoom, solve_widths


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


def test_fit_zoom_is_tighter_for_small_areas_and_clamped():
    assert fit_zoom(0.01, 0.01) > fit_zoom(0.2, 0.2)
    assert fit_zoom(0, 0) <= 16.5 and fit_zoom(5, 5) >= 10
    assert fit_zoom(0.3, 0.01) == fit_zoom(0.3, 0.02)  # width-bound, so height does not matter


def test_compare_html_scales_to_longest_and_marks_selected():
    from sgtransit.ui.components import compare_html

    def plan(total):
        return {
            "total": total,
            "blocks": [
                {
                    "type": "leg",
                    "duration": total,
                    "color": "#123456",
                    "mode": "WALK",
                    "display_mode": "WALK",
                    "route": "",
                }
            ],
        }

    html = compare_html([("A", plan(20), True), ("B", plan(40), False)])
    assert "width:50.0%" in html and "width:100.0%" in html and html.count("cmp-sel") == 1
    assert compare_html([("A", plan(20), True)]) == ""


def test_route_tags_label_what_makes_each_route_different():
    from sgtransit.ui.components import route_tags

    # fastest / cheapest / fewest-changes each go to a different card
    assert route_tags([(40, "2.50", 1), (50, "1.50", 1), (55, "2.00", 0)]) == ["Fastest", "Cheapest", "Fewest changes"]
    # a tie gives no "fastest"; unknown fares are ignored
    assert route_tags([(40, None, 1), (40, None, 1)]) == ["Best match", "Option 2"]
    assert route_tags([(40, "x", 0)]) == ["Best match"]

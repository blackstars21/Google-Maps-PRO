"""Pure layout maths for the proportional journey bar (no HTML, no Streamlit).

A journey is a handful of blocks whose durations can differ by 20x (a 1-minute
interchange next to a 27-minute train ride). Plain `flex: <minutes>` makes the
short ones vanish, so widths are solved here: every segment gets a minimum
share, the surplus is taken from the larger ones proportionally, and the result
is deterministic and testable."""

from __future__ import annotations

import math

MIN_PCT = 3.4  # ~11 px on a 330 px phone bar: a visible, tappable-looking sliver
LABEL_PCT = 11.0  # a segment this wide can carry an in-bar label (icon / line code)


def solve_widths(durations: list[float], min_pct: float = MIN_PCT) -> list[float]:
    """Return percentage widths (sum == 100) proportional to `durations`, but
    never below `min_pct` while the total allows it."""
    n = len(durations)
    if n == 0:
        return []
    if min_pct * n >= 100:  # too many segments to honour a floor: share equally
        return [100.0 / n] * n
    total = float(sum(durations))
    if total <= 0:
        return [100.0 / n] * n
    pinned: set[int] = set()
    widths = [0.0] * n
    for _ in range(n + 1):
        free = [i for i in range(n) if i not in pinned]
        budget = 100.0 - min_pct * len(pinned)
        free_total = sum(durations[i] for i in free)
        if free_total <= 0:
            break
        grew = False
        for i in free:
            w = budget * durations[i] / free_total
            widths[i] = w
            if w < min_pct:
                pinned.add(i)
                grew = True
        if not grew:
            break
    for i in pinned:
        widths[i] = min_pct
    scale = 100.0 / sum(widths)
    return [w * scale for w in widths]


def bar_segments(blocks: list[dict]) -> list[dict]:
    """Blocks from `engine.simulate()` -> drawable segments.

    Each segment: kind ('leg' | 'wait' | 'move'), pct, minutes, mode, color,
    label (short text for inside the bar, '' if it will not fit) and title."""
    used = [b for b in blocks if b["duration"] > 0]
    pcts = solve_widths([b["duration"] for b in used])
    out = []
    for b, pct in zip(used, pcts, strict=True):
        if b["type"] == "leg":
            kind = "leg"
        else:
            kind = "wait" if b.get("kind") == "wait" else "move"
        out.append(
            {
                "kind": kind,
                "pct": round(pct, 3),
                "minutes": b["duration"],
                "mode": b.get("display_mode") or b.get("mode"),
                "route": b.get("route", ""),
                "color": b["color"],
                "title": b.get("title", ""),
                "fits": pct >= LABEL_PCT,
            }
        )
    return out


def axis_positions(
    minutes: list[float], lo: float | None = None, hi: float | None = None, gap: float = 12.0
) -> list[float]:
    """Place points (e.g. bus arrival minutes) on a 0-100 axis, keeping at least
    `gap` percent between neighbours so markers never overlap. Order is kept;
    the result is nudged right then re-centred if it runs off the end."""
    if not minutes:
        return []
    lo = min(minutes) if lo is None else lo
    hi = max(minutes) if hi is None else hi
    span = (hi - lo) or 1.0
    order = sorted(range(len(minutes)), key=lambda i: minutes[i])
    pos = {i: 100.0 * (minutes[i] - lo) / span for i in order}
    prev = None
    for i in order:
        if prev is not None and pos[i] - pos[prev] < gap:
            pos[i] = pos[prev] + gap
        prev = i
    over = pos[order[-1]] - 100.0
    if over > 0:  # shift the cluster back left, then clamp the head at 0
        for i in order:
            pos[i] = max(0.0, pos[i] - over)
        for a, b in zip(order, order[1:], strict=False):
            pos[b] = max(pos[b], pos[a] + gap)
    return [round(pos[i], 2) for i in range(len(minutes))]


def fit_zoom(lon_span: float, lat_span: float, width: float = 340, height: float = 500, pad: float = 0.45) -> float:
    """Web-mercator zoom (deck.gl, 512 px world tile) so a bounding box fits a `width` x `height` px map with
    some breathing room (near the equator, which is fine for Singapore)."""
    lon_span, lat_span = max(lon_span, 0.002), max(lat_span, 0.002)
    zx = math.log2(width * 360.0 / (512.0 * lon_span))
    zy = math.log2(height * 360.0 / (512.0 * lat_span))
    return max(10.0, min(16.5, min(zx, zy) - pad))

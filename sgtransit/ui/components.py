"""Pure HTML builders for the custom-styled parts of the UI.
Everything dynamic goes through `esc()`; nothing here touches Streamlit."""

from __future__ import annotations

from datetime import timedelta

from ..stations import LINE_NAMES, LOAD_LABELS, MODE_STYLE, RAIL, TRANSIT, badge_colors, clean_stop_name, line_code
from ..util import esc, fmt_rel_mins, hm, minutes_between
from .icons import MODE_ICON, icon
from .viz import axis_positions, bar_segments


def header_html(now, demo: bool) -> str:
    pill = (
        "<div class='live-pill demo tnum'><span class='pulse-dot' aria-hidden='true'></span>DEMO DATA</div>"
        if demo
        else f"<div class='live-pill tnum'><span class='pulse-dot' aria-hidden='true'></span>SGT {hm(now)}</div>"
    )
    return (
        "<div class='nav-bar'><div class='brand-wrap'>"
        f"<div class='brand-icon'>{icon('train', 21)}</div><div>"
        "<div class='brand-title' role='heading' aria-level='1'>SG Transit</div>"
        "<div class='brand-sub'>Live buses · station-depth timing</div></div></div>"
        f"{pill}</div>"
    )


def loading_html() -> str:
    card = "<div class='sk'><i></i><i></i><i></i></div>"
    return (
        "<div class='loading' role='status'><div class='loading-in'>"
        f"<div class='loading-track' aria-hidden='true'><div class='loading-train'>{icon('train', 21)}</div></div>"
        "<div class='loading-ttl'>Finding routes</div>"
        "<div class='loading-sub'>Syncing live buses…</div>"
        f"<div class='sk-row' aria-hidden='true'>{card * 3}</div>"
        "<div class='sk sk-hero' aria-hidden='true'><i></i><i></i><i></i></div>"
        "</div></div>"
    )


def summary_html(origin, dest, when) -> str:
    return (
        "<div class='summary-bar'><span class='route-txt'>"
        f"<span class='dot' style='background:#16A34A' aria-hidden='true'></span><span class='nm'>{esc(origin)}</span>"
        "<span class='muted' aria-hidden='true'>→</span><span class='sr-only'> to </span>"
        f"<span class='dot' style='background:#DC2626' aria-hidden='true'></span><span class='nm'>{esc(dest)}</span>"
        f"</span><span class='when'>{esc(when)}</span></div>"
    )


def route_tags(rows) -> list[str]:
    """One short label per route card. rows = [(minutes, fare_text_or_None, changes), ...]
    in display order. A label is only given when it tells the routes apart."""

    def fare(f):
        try:
            return float(f)
        except (TypeError, ValueError):
            return None

    fares = [fare(r[1]) for r in rows]
    picks = []
    for i in range(len(rows)):
        tag = None
        if len(rows) > 1:
            mins, chg = [r[0] for r in rows], [r[2] for r in rows]
            known = [f for f in fares if f is not None]
            if mins[i] == min(mins) and mins.count(min(mins)) == 1:
                tag = "Fastest"
            elif fares[i] is not None and len(known) > 1 and fares[i] == min(known) and known.count(min(known)) == 1:
                tag = "Cheapest"
            elif chg[i] == min(chg) and chg.count(min(chg)) == 1:
                tag = "Fewest changes"
        picks.append(tag or ("Best match" if i == 0 else f"Option {i + 1}"))
    return picks


def mode_badge(b) -> str:
    mode, dm, c, route = b["mode"], b["display_mode"], b["color"], b["route"]
    if mode in RAIL:
        code = line_code(route)
        name = LINE_NAMES.get(code, MODE_STYLE[mode]["name"])
        bg, fg = badge_colors(c)
        return (
            f"<span class='line-badge' style='background:{bg};color:{fg}'>{esc(code or MODE_STYLE[mode]['name'])}</span>"
            f"<span class='line-name'>{esc(name)}</span>"
        )
    label = (route or "Bus") if mode == "BUS" else MODE_STYLE[dm]["name"]
    return f"<span class='mode-badge' style='--c:{c}'>{icon(MODE_ICON[dm], 14)}{esc(label)}</span>"


def _seg_label(s) -> str:
    if not s["fits"]:
        return ""
    if s["kind"] == "wait":
        return f"{s['minutes']}m"
    if s["kind"] != "leg":
        return ""
    if s["mode"] in RAIL:
        txt = line_code(s["route"]) or MODE_STYLE[s["mode"]]["name"]
    elif s["mode"] == "BUS":
        txt = s["route"] or "Bus"
    else:
        return icon(MODE_ICON[s["mode"]], 14)
    return esc(txt)


def journey_bar_html(plan, cls="") -> str:
    """Proportional bar: widths solved in viz.py (min sliver width), in-bar
    labels where they fit, hatching for waiting so it never relies on colour."""
    out = []
    for s in bar_segments(plan["blocks"]):
        title = esc(f"{s['title']} · {s['minutes']} min")
        if s["kind"] == "leg":
            style = f"flex:{s['pct']} 1 0;background:{s['color']}"
            out.append(f"<div class='seg seg-leg' style='{style}' title='{title}'>{_seg_label(s)}</div>")
        else:
            c = "seg-wait" if s["kind"] == "wait" else "seg-move"
            out.append(f"<div class='seg {c} tnum' style='flex:{s['pct']} 1 0' title='{title}'>{_seg_label(s)}</div>")
    return f"<div class='prop-bar {cls}' role='img' aria-label='Journey split into walking, riding and waiting'>{''.join(out)}</div>"


def _stat(lbl, val, sub="") -> str:
    return (
        f"<div class='stat'><div class='stat-lbl'>{esc(lbl)}</div>"
        f"<div class='stat-val'>{val}</div><div class='stat-sub'>{esc(sub)}&nbsp;</div></div>"
    )


def hero_html(plan, mode, now, cal, fare, walk_m, changes=0) -> str:
    total, extra = plan["total"], plan["worst_extra"]
    walk_txt = f"{walk_m:,} m" if walk_m else "—"

    if mode == "arr" and not cal and (plan.get("late") or plan.get("passed")):
        # The leave-by time is gone (or can't be met): `plan` is the leave-now plan; lead with that.
        target = plan["target"]
        late_by = max(0, minutes_between(target, plan["arrive"]))
        kicker, big = "Earliest arrival", hm(plan["arrive"])
        chip, chip_cls = (f"{late_by}m late", "bad") if late_by else ("In time", "ok")
        meta = f"Leave now · {total} min door to door · target was {hm(target)}"
        stats = _stat("Leave", "now", hm(plan["start"])) + _stat("Target", hm(target), "arrive by")
    elif mode == "arr" and not cal:
        leave, target, arrive = plan["start"], plan["target"], plan["arrive"]
        until = minutes_between(now, leave)
        if plan.get("late"):
            chip, chip_cls = "Can't make it", "bad"
        elif until > 0:
            chip, chip_cls = fmt_rel_mins(until), ""
        elif until >= -1:
            chip, chip_cls = "Leave now", ""
        else:
            chip, chip_cls = "Time passed", "bad"
        early = minutes_between(arrive, target)
        kicker, big = "Leave by", hm(leave)
        meta = f"Arrive {hm(arrive)} · {total} min door to door" + (f" · {early}m spare" if early > 0 else "")
        stats = _stat("Leave earlier", hm(leave - timedelta(minutes=extra)), f"+{extra}m cushion") + _stat(
            "Target", hm(target), "arrive by"
        )
    else:
        start, arrive = plan["start"], plan["arrive"]
        until = minutes_between(now, start)
        kicker = "Synced · arrive" if cal else "Arrive"
        big, chip, chip_cls = hm(arrive), f"{total} min", ""
        if cal:
            meta = f"From your current stop at {hm(start)}"
        elif mode == "now" or until <= 0:
            meta = f"Leave now · {hm(start)}"
        else:
            meta = f"Leave {hm(start)} · {fmt_rel_mins(until)}"

        stats = _stat("Worst case", hm(arrive + timedelta(minutes=extra)), f"+{extra}m") + _stat(
            "Changes", str(changes), "transfers" if changes else "direct"
        )
    third = _stat("Walk", walk_txt, f"fare S${fare}" if fare else "")
    left = f"<span class='sw sw-move'></span>{plan['move']}m moving"
    right = [f"<span class='sw sw-wait'></span>{plan['wait']}m waiting"]
    if plan["buffer"]:
        right.append(f"{plan['buffer']}m buffer")
    return (
        "<div class='hero' role='region' aria-label='Journey summary'><div class='hero-top'><div>"
        f"<div class='hero-kicker'>{icon('flag', 13)}{esc(kicker)}</div>"
        f"<div class='hero-big'>{esc(big)}</div></div>"
        f"<div class='hero-chip {chip_cls}'>{esc(chip)}</div></div>"
        f"<div class='hero-meta'>{esc(meta)}</div>"
        f"<div class='hero-stats'>{stats}{third}</div>"
        f"{journey_bar_html(plan)}"
        f"<div class='split-labels'><span>{left}</span><span>{' · '.join(right)}</span></div></div>"
    )


def compare_html(rows) -> str:
    """rows: [(label, plan, selected)] -> aligned bars on one shared minutes axis,
    so the eye can rank options by length without reading numbers."""
    if len(rows) < 2:
        return ""
    longest = max(p["total"] for _, p, _ in rows) or 1
    out = []
    for label, p, selected in rows:
        w = max(8.0, 100.0 * p["total"] / longest)
        out.append(
            f"<div class='cmp-row{' cmp-sel' if selected else ''}'><span class='cmp-lbl'>{esc(label)}</span>"
            f"<div class='cmp-track'><div style='width:{w:.1f}%'>{journey_bar_html(p, 'sm')}</div></div>"
            f"<span class='cmp-min tnum'>{p['total']}m</span></div>"
        )
    return f"<div class='cmp' aria-label='Options compared on one time scale'>{''.join(out)}</div>"


def slack_html(sl) -> str:
    return (
        f"<div class='slack-pill'><span>{icon('clock', 15)} Leave as late as "
        f"<strong class='tnum'>{hm(sl['leave_by'])}</strong> and still catch "
        f"{icon('bus', 14)} {esc(sl['route'])} at <span class='tnum'>{hm(sl['eta'])}</span></span>"
        f"<span class='tnum' style='white-space:nowrap'>{sl['mins']}m spare</span></div>"
    )


def banner_html(ic, text) -> str:
    return f"<div class='banner'>{icon(ic, 16)}<span>{esc(text)}</span></div>"


def connector_html(b) -> str:
    return (
        "<div class='tl-item'><div class='tl-rail'>"
        f"<div class='tl-dot-sm' style='background:{b['color']}'></div><div class='tl-line'></div></div>"
        "<div class='tl-content'><div class='connector-pill'>"
        f"<span>{icon(b['icon'], 14)}{esc(b['title'])}</span>"
        f"<span class='tnum muted' style='white-space:nowrap;font-weight:600'>{hm(b['start'])} · +{b['duration']}m</span>"
        "</div></div></div>"
    )


def leg_html(b, leg, picker_key="") -> str:
    """`picker_key`: the bus-picker container drawn under this card, which then carries the rail on."""
    meta = f"Arrive {hm(b['end'])}" + (f" · {b['sub']}" if b["sub"] else "")
    link = ""
    if b["mode"] == "WALK" and leg.get("from_ll") and leg.get("to_ll"):
        tm = "bicycling" if b["display_mode"] == "BIKE" else "walking"
        url = (
            f"https://www.google.com/maps/dir/?api=1&origin={leg['from_ll']}&destination={leg['to_ll']}&travelmode={tm}"
        )
        link = f" · <a href='{esc(url)}' target='_blank' rel='noopener noreferrer'>directions ↗</a>"

    strip = ""
    bus = b.get("bus")
    if bus:
        load = LOAD_LABELS.get(bus.get("load"), "")
        src = "Your pick" if bus.get("picked") else ("Live" if bus.get("live") else "Projected")
        wait = max(0, minutes_between(b["reach"], bus["eta"]))
        strip = (
            "<div class='live-bus-strip'>"
            f"<span>{icon('bus', 14)} {src}: bus at <strong class='tnum'>{hm(bus['eta'])}</strong> ({wait}m wait)</span>"
            f"<span>{esc(load)}</span></div>"
        )

    stops_html = ""
    stops = leg.get("stops") or []
    if b["mode"] in TRANSIT and len(stops) > 2 and not b["is_cal"]:
        rows = "".join(
            f"<li><span class='tnum'>{hm(b['end'] - timedelta(minutes=s['rem_min']))}</span><span>{esc(s['name'])}</span></li>"
            for s in stops
        )
        stops_html = (
            f"<details class='stops'><summary>{len(stops) - 1} stops · show all</summary><ol>{rows}</ol></details>"
        )

    c = b["color"]
    # End this rail at the card (no overhang) and let the picker's ::before continue it in the same colour.
    rail_end = ";margin-bottom:0" if picker_key else ""
    rail_on = (
        f"<style>div[class*='st-key-buspick_'].st-key-{picker_key}::before{{background:{c}66}}</style>"
        if picker_key
        else ""
    )
    return rail_on + (
        "<div class='tl-item'><div class='tl-rail'>"
        f"<div class='tl-dot' style='background:{c};box-shadow:0 0 0 4px {c}2B'></div>"
        f"<div class='tl-line' style='background:{c}66{rail_end}'></div></div>"
        f"<div class='tl-content'><div class='leg-box' style='border-left:4px solid {c}'>"
        f"<div class='leg-header'><div class='leg-head-l'>{mode_badge(b)}"
        f"<span class='leg-clock tnum'>{hm(b['start'])} → {hm(b['end'])}</span></div>"
        f"<span class='leg-dur-pill tnum'>{b['duration']}m</span></div>"
        f"<div class='leg-name'>{esc(b['title'])}</div>"
        f"<div class='leg-meta'>{esc(meta)}{link}</div>{strip}{stops_html}</div></div></div>"
    )


def arrive_html(dest_name, arrive) -> str:
    return (
        "<div class='tl-item'><div class='tl-rail'><div class='tl-dot' style='background:#16A34A;box-shadow:0 0 0 4px #16A34A2B'></div></div>"
        "<div class='tl-content'><div class='arrive-pill'>"
        f"<span>{icon('pin', 17)} Arrive at {esc(clean_stop_name(dest_name) or 'Destination')}</span>"
        f"<span class='tnum'>{hm(arrive)}</span></div></div></div>"
    )


def bus_axis_html(reach, window, picked_eta=None) -> str:
    """Buses on one time axis relative to when you reach the stop, so the gap
    between 'catch this one' and 'wait for the next' is visible at a glance."""
    offs = [minutes_between(reach, it["bus"]["eta"]) for it in window]
    pos = axis_positions([0, *offs], gap=13.0)
    out = [
        f"<div class='bx-pt bx-you' style='left:{pos[0]}%'><i></i><b class='tnum'>You {hm(reach)}</b></div>",
    ]
    for it, p in zip(window, pos[1:], strict=True):
        wb = it["bus"]
        cls = "bx-pt bx-bus" + (" bx-likely" if it["is_likely"] else "")
        out.append(
            f"<div class='{cls}' style='left:{p}%'><i>{icon('bus', 10)}</i><b class='tnum'>{hm(wb['eta'])}</b></div>"
        )
    return f"<div class='bx' aria-hidden='true'><div class='bx-line'></div>{''.join(out)}</div>"


def bus_card_html(item, wb, rel, info, is_pick, bus_picked) -> str:
    cls = "bus-card" + (
        " bus-card-picked" if is_pick else (" bus-card-likely" if item["is_likely"] and not bus_picked else "")
    )
    return (
        f"<div class='{cls}'><div class='bus-role'>{esc(item['role'])}</div>"
        f"<div class='bus-eta'>{hm(wb['eta'])}</div><div class='bus-wait'>{esc(rel)}</div>"
        f"<div class='bus-info'>{esc(info)}</div></div>"
    )


def place_finding_html() -> str:
    """Placeholder shown under a From/To box while the place is looked up. Same height as the result (no jump)."""
    return (
        "<div class='place' role='status'><span class='pl-ind' aria-hidden='true'></span>"
        "<span class='pl-find'>Finding place…</span></div>"
    )


def place_found_html(name: str, postal: str, fresh: bool) -> str:
    """The resolved place: 📍 name, plus the postal code as its own chip. `fresh` plays the reveal."""
    chip = f"<span class='pl-postal'>{esc(postal)}</span>" if postal else ""
    return (
        f"<div class='place {'pl-fresh' if fresh else ''}'><span class='pl-pin' aria-hidden='true'>📍</span>"
        f"<span class='pl-name'>{esc(name)}</span>{chip}</div>"
    )

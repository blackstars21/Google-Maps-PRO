"""Journey engine — the single source of truth for every number on screen.

Ranking, hero cards, timeline and arrive-by all call `simulate()`.
Pure functions: network access is injected via `lookup(stop_code, service_no)
-> (arrivals | None, error | None)`, which makes this module easy to test.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .config import LIVE_WINDOW, RAIN_WALK_WEIGHT, TRANSFER_PREF_MAX_MIN
from .stations import (
    MODE_STYLE,
    RAIL,
    STATION_INTERCHANGE_BUFFERS,
    TRANSIT,
    get_line_color,
)
from .util import compute_cycle_minutes, minutes_between


def _default_lookup(stop_code, service_no):
    from . import clients  # lazy: keeps the engine importable without requests

    return clients.bus_service(stop_code, service_no)


def is_internal_rail_walk(legs, i) -> bool:
    """A short paid-area WALK between two rail legs at the same interchange."""
    if i <= 0 or i >= len(legs) - 1:
        return False
    prev_lg, cur, nxt = legs[i - 1], legs[i], legs[i + 1]
    if cur["mode"] != "WALK" or prev_lg["mode"] not in RAIL or nxt["mode"] not in RAIL:
        return False
    same = prev_lg["to_name"].lower().strip() == nxt["from_name"].lower().strip()
    return same or cur.get("dist_m", 0) <= 180


_COVERED_HINTS = ("mrt", "lrt", "interchange", "station", "mall", "plaza", "centre", "center")


def is_sheltered_walk(legs, i) -> bool:
    """True if a WALK leg is probably under cover: marked by the user, inside a
    rail interchange, or a link between two stations/malls (underground or
    linkway). OneMap has no shelter data, so this is a heuristic the user can
    override per leg (the `sheltered` flag)."""
    leg = legs[i]
    if leg["mode"] != "WALK":
        return False
    if "sheltered" in leg and leg["sheltered"] is not None:
        return bool(leg["sheltered"])
    if is_internal_rail_walk(legs, i):
        return True
    a, b = leg["from_name"].lower(), leg["to_name"].lower()
    return any(h in a for h in _COVERED_HINTS) and any(h in b for h in _COVERED_HINTS)


def move_minutes(leg, cfg) -> int:
    if leg["mode"] != "WALK":
        return int(leg["duration"])
    if leg.get("use_bike"):
        return compute_cycle_minutes(leg.get("dist_m", 0), cfg["bike_speed"], cfg["bike_lock_min"])
    return max(1, round(leg["duration"] / cfg["walk_speed"]))


def weighted_transfers(legs):
    transit = [lg for lg in legs if lg["mode"] in TRANSIT]
    if len(transit) <= 1:
        return 0.0, 0
    c_eff = sum(1.25 if lg["mode"] == "BUS" else 1.0 for lg in transit[1:])
    return c_eff, len(transit) - 1


def transfer_kinds(legs) -> list[str]:
    """Kind of each change between consecutive transit legs: 'rail' (MRT/LRT to
    MRT/LRT), 'mixed' (MRT <-> bus) or 'bus' (bus to bus)."""
    transit = [lg for lg in legs if lg["mode"] in TRANSIT]
    kinds = []
    for a, b in zip(transit, transit[1:], strict=False):
        rails = (a["mode"] in RAIL) + (b["mode"] in RAIL)
        kinds.append({2: "rail", 1: "mixed", 0: "bus"}[rails])
    return kinds


def transfer_pref_penalty(legs, pref) -> float:
    """Ranking penalty (minutes) for the share of changes that are of the
    disliked type. Scales with the share, so between two routes with the same
    number of changes it can swing the ranking by < 7.5 min and never more."""
    disliked = {"mrt_mrt": "mixed", "mrt_bus": "rail"}.get(pref)
    kinds = transfer_kinds(legs)
    if not disliked or not kinds:
        return 0.0
    return TRANSFER_PREF_MAX_MIN * kinds.count(disliked) / len(kinds)


def select_bus_window(arrivals, reach_dt):
    """Earlier / Likely / Next (/ After) buses around the time you reach the stop,
    projecting beyond LTA's 3 live buses using the observed headway."""
    if not arrivals:
        return [], False
    gaps = [(b["eta"] - a["eta"]) for a, b in zip(arrivals, arrivals[1:], strict=False)]
    gaps = [g for g in gaps if g.total_seconds() >= 120]
    headway = sorted(gaps)[len(gaps) // 2] if gaps else timedelta(minutes=12)

    ext = [{**b, "est": False} for b in arrivals]
    all_before = all(b["eta"] < reach_dt for b in ext)
    while ext[-1]["eta"] < reach_dt and len(ext) < 15:
        ext.append({"eta": ext[-1]["eta"] + headway, "load": "", "type": "", "wab": False, "est": True})

    tolerance = timedelta(seconds=30)
    likely_idx = next((i for i, b in enumerate(ext) if b["eta"] >= reach_dt - tolerance), None)
    if likely_idx is None:
        return [], all_before
    if likely_idx + 1 >= len(ext):
        ext.append({"eta": ext[-1]["eta"] + headway, "load": "", "type": "", "wab": False, "est": True})

    def tag(b):
        return " (est)" if b["est"] else ""

    window = []
    if likely_idx > 0:
        b = ext[likely_idx - 1]
        window.append({"role": "⏪ Earlier" + tag(b), "is_likely": False, "bus": b})
    b = ext[likely_idx]
    window.append({"role": "🎯 Likely" + tag(b), "is_likely": True, "bus": b})
    b = ext[likely_idx + 1]
    window.append({"role": "⏩ Next" + tag(b), "is_likely": False, "bus": b})
    if likely_idx == 0 and len(ext) >= 3:
        b = ext[2]
        window.append({"role": "⏭️ After" + tag(b), "is_likely": False, "bus": b})
    return window, all_before


def resolve_bus(leg, reach_dt, live, lookup=None):
    """Wait (min) at a bus stop + live info. A bus the user picked by hand is stored
    as an absolute ETA, so it stays correct as the clock moves."""
    lookup = lookup or _default_lookup
    window, all_before = [], False
    if live and leg.get("stop_code") and leg.get("route"):
        arrivals, _ = lookup(leg["stop_code"], leg["route"])
        if arrivals:
            window, all_before = select_bus_window(arrivals, reach_dt)

    picked = leg.get("picked_eta")
    if picked:
        eta = datetime.fromisoformat(picked)
        if eta >= reach_dt - timedelta(minutes=1):
            nxt = next((w["bus"]["eta"] for w in window if w["bus"]["eta"] > eta + timedelta(minutes=1)), None)
            return max(0, minutes_between(reach_dt, eta)), {
                "eta": eta,
                "next_eta": nxt,
                "load": "",
                "type": "",
                "est": False,
                "live": False,
                "picked": True,
                "window": window,
                "all_before": all_before,
            }

    likely = next((w for w in window if w["is_likely"]), None)
    if likely:
        b = likely["bus"]
        i = window.index(likely)
        nxt = window[i + 1]["bus"]["eta"] if i + 1 < len(window) else None
        return max(0, minutes_between(reach_dt, b["eta"])), {
            "eta": b["eta"],
            "next_eta": nxt,
            "load": b.get("load", ""),
            "type": b.get("type", ""),
            "est": b["est"],
            "live": not b["est"],
            "picked": False,
            "window": window,
            "all_before": all_before,
        }
    return int(leg.get("wait", 0)), None


def simulate(legs, start_dt, cfg, live, cal=None, lookup=None):
    """Walk the journey forward from start_dt and build the full timeline."""
    start_idx = 0
    if cal:
        start_idx = cal["leg_idx"]
        start_dt = datetime.fromisoformat(cal["cal_dt"])

    blocks = []
    state = {"cursor": start_dt}
    move_total = wait_total = worst_extra = exposed_walk = 0
    slack = None
    seen_transit = False
    use_buf = cfg["use_station_buffers"]

    def connector(icon, title, mins, color, kind):
        end = state["cursor"] + timedelta(minutes=mins)
        blocks.append(
            {
                "type": "connector",
                "icon": icon,
                "title": title,
                "start": state["cursor"],
                "end": end,
                "duration": mins,
                "color": color,
                "kind": kind,
            }
        )
        state["cursor"] = end

    for i in range(start_idx, len(legs)):
        leg = legs[i]
        mode = leg["mode"]
        prev_lg = legs[i - 1] if i > start_idx else None
        nxt = legs[i + 1] if i + 1 < len(legs) else None
        is_cal = bool(cal) and i == start_idx

        # In-station transfer walk → compact connector, not a full leg card.
        if mode == "WALK" and not is_cal and is_internal_rail_walk(legs, i):
            m = max(1, round(leg["duration"] / cfg["walk_speed"]))
            connector("transfer", f"Transfer at {leg['from_name']}", m, "#8B5CF6", "move")
            move_total += m
            continue

        # Station entry or same-platform interchange
        absorbed = 0  # buffer minutes that overlap OneMap's timetable slack
        if use_buf and mode in RAIL and not is_cal:
            if prev_lg is not None and prev_lg["mode"] in RAIL:
                m = STATION_INTERCHANGE_BUFFERS.get(leg["from_name"].lower(), 3)
                if m > 0:
                    connector("transfer", f"Interchange at {leg['from_name']}", m, "#8B5CF6", "move")
                    move_total += m
                    absorbed = m
            elif not (prev_lg is not None and is_internal_rail_walk(legs, i - 1)):
                m = int(leg.get("entry_buf", 0))
                if m > 0:
                    connector("down", f"Enter {leg['from_name']} → platform", m, "#64748B", "move")
                    move_total += m
                    absorbed = m

        reach = state["cursor"]
        bus = None
        biked = mode == "WALK" and bool(leg.get("use_bike")) and not is_cal
        if is_cal:
            move, wait = int(cal["rem_min"]), 0
            title, sub = f"{cal['stop_name']} → {leg['to_name']}", "Synced · remaining ride"
        else:
            move = move_minutes(leg, cfg)
            title, sub = leg["title"], leg["subtitle"]
            if biked:
                title = f"Cycle to {leg['to_name']}"
                sub = f"{leg.get('dist_m', 0)} m · {cfg['bike_speed']:.1f} km/h + lights & {cfg['bike_lock_min']}m lock"
            if mode == "BUS":
                wait, bus = resolve_bus(leg, reach, live, lookup)
            elif mode in RAIL:
                # OneMap's wait is idle time at the platform *after* you arrive; the
                # street->platform / interchange buffer is spent inside that slack, so
                # only the remainder is waiting. (Arrival never beats the timetable.)
                wait = max(0, int(leg.get("wait", 0)) - absorbed)
            else:
                wait = 0

        if mode in TRANSIT and not seen_transit and not is_cal and start_idx == 0:
            if bus and bus.get("live") and wait >= 1:
                slack = {
                    "mins": wait,
                    "eta": bus["eta"],
                    "route": leg["route"],
                    "leave_by": start_dt + timedelta(minutes=wait),
                }
        if mode in TRANSIT:
            seen_transit = True

        if wait > 0:
            tag = " · live" if bus and bus.get("live") else (" · your pick" if bus and bus.get("picked") else "")
            connector("clock", f"Wait for {leg['route'] or MODE_STYLE[mode]['name']}{tag}", wait, "#94A3B8", "wait")
            wait_total += wait

        display_mode = "BIKE" if biked else mode
        style = MODE_STYLE[display_mode]
        color = get_line_color(leg["route"], style["color"]) if mode in RAIL else style["color"]
        start, end = state["cursor"], state["cursor"] + timedelta(minutes=move)
        blocks.append(
            {
                "type": "leg",
                "leg_idx": i,
                "is_cal": is_cal,
                "mode": mode,
                "display_mode": display_mode,
                "route": leg["route"],
                "stop_code": leg.get("stop_code", ""),
                "reach": reach,
                "start": start,
                "end": end,
                "duration": move,
                "color": color,
                "title": title,
                "sub": sub,
                "bus": bus,
            }
        )
        state["cursor"] = end
        move_total += move
        if mode == "WALK" and not is_cal and not is_sheltered_walk(legs, i):
            exposed_walk += move

        if mode in TRANSIT and not is_cal:
            if bus and bus.get("next_eta"):
                worst_extra += max(0, minutes_between(bus["eta"], bus["next_eta"]))
            else:
                worst_extra += max(0, int(leg.get("headway", 0)) - wait)

        if use_buf and mode in RAIL:
            next_rail = nxt is not None and nxt["mode"] in RAIL
            to_internal = nxt is not None and is_internal_rail_walk(legs, i + 1)
            if not next_rail and not to_internal:
                m = int(leg.get("exit_buf", 0))
                if m > 0:
                    connector("up", f"Exit {leg['to_name']} → street", m, "#64748B", "move")
                    move_total += m

    if cfg["extra_buffer"] > 0:
        connector("shield", "Personal safety buffer", int(cfg["extra_buffer"]), "#78716C", "buffer")

    return {
        "start": start_dt,
        "arrive": state["cursor"],
        "total": minutes_between(start_dt, state["cursor"]),
        "move": move_total,
        "wait": wait_total,
        "buffer": int(cfg["extra_buffer"]),
        "worst_extra": worst_extra,
        "exposed_walk": exposed_walk,
        "blocks": blocks,
        "slack": slack,
        "live": live,
        "late": False,
        "target": None,
    }


def plan_trip(legs, cfg, ref_dt, mode, now, cal=None, lookup=None):
    """mode: 'now' | 'dep' | 'arr'.

    Arrive-by binary-searches the latest departure that still makes the target
    with live buses (arrival is monotone in departure time)."""
    if cal:
        return simulate(legs, None, cfg, live=True, cal=cal, lookup=lookup)
    if mode != "arr":
        return simulate(legs, ref_dt, cfg, live=abs(ref_dt - now) <= LIVE_WINDOW, lookup=lookup)
    static = simulate(legs, ref_dt, cfg, live=False, lookup=lookup)
    guess = ref_dt - timedelta(minutes=static["total"])
    live = abs(guess - now) <= LIVE_WINDOW
    if not live:
        plan = simulate(legs, guess, cfg, live=False, lookup=lookup)
        plan["target"] = ref_dt
        return plan

    lo_dt = guess - timedelta(minutes=60)
    best = simulate(legs, lo_dt, cfg, live=True, lookup=lookup)
    if best["arrive"] > ref_dt:  # unreachable: show the earliest arrival leaving now
        best = simulate(legs, max(now.replace(second=0, microsecond=0), lo_dt), cfg, live=True, lookup=lookup)
        best.update(target=ref_dt, late=True)
        return best
    lo, hi = 0, max(0, minutes_between(lo_dt, ref_dt))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        p = simulate(legs, lo_dt + timedelta(minutes=mid), cfg, live=True, lookup=lookup)
        if p["arrive"] <= ref_dt:
            lo, best = mid, p
        else:
            hi = mid - 1
    best["target"] = ref_dt
    return best


def route_score(plan, legs, cfg):
    c_eff, n_tr = weighted_transfers(legs)
    penalty = cfg["hassle_weight"] * (1.5 * c_eff * c_eff + 1.5 * c_eff)
    penalty += transfer_pref_penalty(legs, cfg.get("transfer_pref"))
    if cfg.get("rain_mode"):
        penalty += RAIN_WALK_WEIGHT * plan.get("exposed_walk", 0)
    return plan["total"] + penalty, n_tr

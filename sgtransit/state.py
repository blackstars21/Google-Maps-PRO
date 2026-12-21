"""Session state, URL sync, snapshots and the search action."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import time as _time
import uuid
from datetime import datetime, time, timedelta

import streamlit as st

from . import clients, demo
from .config import (
    DEFAULTS,
    SID_RE,
    SNAPSHOT_DIR,
    SNAPSHOT_MAX_AGE,
    demo_mode,
)
from .engine import plan_trip, route_score
from .parsing import parse_itinerary
from .stations import clean_stop_name
from .util import distance_m, now_sgt, parse_coord, parse_hhmm, redact, resolve_ref_dt

ss = st.session_state
MODE_LABELS = {"now": "Now", "dep": "Leave at", "arr": "Arrive by"}
MODE_CODES = {v: k for k, v in MODE_LABELS.items()}
MAX_NAME_LEN = 90

# Widget keys that must survive while their widget is hidden (Streamlit otherwise
# deletes a widget's state on any run where it isn't rendered).
KEEP_ALIVE = ["time_mode", "trip_time", "origin_text", "dest_text", "via_text", "show_map", *DEFAULTS]


# ----------------------------------------------------------------- basic state
def init_state(qp) -> datetime:
    boot = now_sgt()

    def init(k, v):
        if k not in ss:
            ss[k] = v

    init("time_mode", MODE_LABELS.get(qp.get("m", ""), "Now"))
    init("_mode_last", ss.time_mode)
    init("trip_time", parse_hhmm(qp.get("t")) or time(boot.hour, boot.minute))
    init("origin_text", (qp.get("fn", "") or "")[:MAX_NAME_LEN])
    init("dest_text", (qp.get("tn", "") or "")[:MAX_NAME_LEN])
    init("via_text", "")
    for k, v in {
        "origin_pick": None,
        "dest_pick": None,
        "trip": None,
        "selected": 0,
        "active_legs": [],
        "calibration": None,
        "search_open": True,
        "route_ver": 0,
        "quick_ver": 0,
        "recents": [],
        "show_map": False,
        "flash": None,
        "_pending": None,
        "_quick_map": {},
    }.items():
        init(k, v)
    for k, v in DEFAULTS.items():
        init(k, v)
    for k in KEEP_ALIVE:
        if k in ss:
            ss[k] = ss[k]
    if ss.time_mode == "Now":  # live mode: the clock drives the plan
        ss.trip_time = time(boot.hour, boot.minute)
    return boot


def cfg() -> dict:
    return {k: ss[k] for k in DEFAULTS}


def mode_code() -> str:
    return MODE_CODES.get(ss.time_mode, "now")


def current_ref_dt(now: datetime | None = None) -> datetime:
    now = now or now_sgt()
    if mode_code() == "now":
        return now.replace(second=0, microsecond=0)
    return resolve_ref_dt(ss.trip_time, now)


def favourites() -> dict:
    if demo_mode():
        raw = demo.FAVOURITES
    else:
        try:
            raw = dict(st.secrets.get("favourites", {}))
        except Exception:  # noqa: BLE001
            return {}
    favs = {}
    for name, val in raw.items():
        pt = parse_coord(val)
        if pt:
            favs[str(name)] = {
                "SEARCHVAL": str(name),
                "POSTAL": "★",
                "LATITUDE": str(pt[0]),
                "LONGITUDE": str(pt[1]),
                "SOURCE": "FAV",
            }
    return favs


def place_label(item) -> str:
    src = item.get("SOURCE")
    name = clean_stop_name(item["SEARCHVAL"]) if src == "OneMap" else item["SEARCHVAL"]
    postal = item.get("POSTAL", "NIL")
    if src == "FAV":
        return f"★ {name}"
    return f"{name} ({postal})" if postal and postal not in ("NIL", "GPS", "OSM", "") else name


def place_parts(item) -> tuple[str, str]:
    """(name, postal code or "") for showing the two apart."""
    src = item.get("SOURCE")
    name = clean_stop_name(item["SEARCHVAL"]) if src == "OneMap" else item["SEARCHVAL"]
    postal = item.get("POSTAL", "NIL")
    if src == "FAV":
        return f"★ {name}", ""
    return name, postal if postal and postal not in ("NIL", "GPS", "OSM", "") else ""


# ------------------------------------------------------------------- snapshots
def _snapshot_path(sid):
    if not sid or not SID_RE.fullmatch(str(sid)):
        return None
    return os.path.join(SNAPSHOT_DIR, f"{sid}.json")


def purge_snapshots() -> None:
    """Delete snapshots older than the max age (once per session)."""
    try:
        cutoff = _time.time() - SNAPSHOT_MAX_AGE.total_seconds()
        for fn in os.listdir(SNAPSHOT_DIR):
            p = os.path.join(SNAPSHOT_DIR, fn)
            if os.path.getmtime(p) < cutoff:
                os.remove(p)
    except OSError:
        pass


def save_snapshot() -> None:
    trip = ss.trip
    path = _snapshot_path(trip.get("sid")) if trip else None
    if not path:
        return
    data = {
        "trip": trip,
        "selected": ss.selected,
        "active_legs": ss.active_legs,
        "calibration": ss.calibration,
        "time_mode": ss.time_mode,
        "trip_time": ss.trip_time.strftime("%H:%M"),
        "cfg": cfg(),
    }
    raw = json.dumps(data, sort_keys=True, default=str)
    sig = hashlib.blake2b(raw.encode("utf-8"), digest_size=8).hexdigest()
    if ss.get("_snap_sig") == sig:
        return
    try:
        os.makedirs(SNAPSHOT_DIR, mode=0o700, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps({**data, "saved_at": now_sgt().isoformat()}, default=str))
        os.replace(tmp, path)  # atomic
        ss._snap_sig = sig
    except OSError:
        pass


SNAPSHOT_MAX_BYTES = 2_000_000
# Sane bounds for restored settings (a corrupt/edited snapshot must not divide by zero).
# They must match the widget ranges in ui/views.py (Streamlit raises if a value is outside them).
_CFG_BOUNDS = {
    "walk_speed": (0.7, 1.5),
    "bike_speed": (8.0, 20.0),
    "bike_lock_min": (0, 6),
    "extra_buffer": (0, 30),
    "hassle_weight": (0.0, 2.0),
}
_CFG_CHOICES = {"transfer_pref": {"none", "mrt_mrt", "mrt_bus"}}


def _clean_cfg(raw) -> dict:
    """Keep only known settings of the right type, clamped to sane ranges."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, default in DEFAULTS.items():
        if k not in raw:
            continue
        v = raw[k]
        if isinstance(default, bool):
            if isinstance(v, bool):
                out[k] = v
        elif isinstance(default, (int, float)):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf"):
                lo, hi = _CFG_BOUNDS.get(k, (0.0, 100.0))
                v = min(max(v, lo), hi)
                out[k] = int(v) if isinstance(default, int) else float(v)
        elif isinstance(v, str) and v in _CFG_CHOICES.get(k, ()):
            out[k] = v
    return out


def _valid_trip(t) -> bool:
    try:
        opts = t["options"]
        return (
            isinstance(opts, list)
            and bool(opts)
            and all(isinstance(o, dict) and isinstance(o["legs"], list) and o["legs"] for o in opts)
            and isinstance(t["origin_name"], str)
            and isinstance(t["dest_name"], str)
        )
    except (KeyError, TypeError):
        return False


def load_snapshot(sid):
    """Returns 'ok', 'stale' (data loaded but should re-plan) or None."""
    path = _snapshot_path(sid)
    if not path or not os.path.exists(path):
        return None
    try:
        if os.path.getsize(path) > SNAPSHOT_MAX_BYTES:
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        age = now_sgt() - datetime.fromisoformat(data["saved_at"])
        if age > SNAPSHOT_MAX_AGE or not _valid_trip(data["trip"]):
            return None
        trip = data["trip"]
        # Validate everything first; touch session state only once it all checks out.
        mode_label = data.get("time_mode")
        mode_label = mode_label if mode_label in MODE_CODES else "Now"
        n_opts = len(trip["options"])
        selected = max(0, min(int(data.get("selected", 0)), n_opts - 1))
        legs = data.get("active_legs")
        if not (isinstance(legs, list) and legs and all(isinstance(x, dict) and "mode" in x for x in legs)):
            legs = copy.deepcopy(trip["options"][selected]["legs"])
        cal = data.get("calibration")
        if cal is not None and not (isinstance(cal, dict) and {"leg_idx", "cal_dt", "rem_min"} <= cal.keys()):
            cal = None
        if cal is not None:
            if not 0 <= int(cal["leg_idx"]) < len(legs):
                cal = None
            else:
                datetime.fromisoformat(cal["cal_dt"])
        trip_time = parse_hhmm(data.get("trip_time"))
        clean = _clean_cfg(data.get("cfg"))

        ss.trip, ss.selected, ss.active_legs, ss.calibration = trip, selected, legs, cal
        ss.time_mode = mode_label
        ss._mode_last = ss.time_mode
        if ss.time_mode != "Now" and trip_time:
            ss.trip_time = trip_time
        for k, v in clean.items():
            ss[k] = v
        ss.origin_text, ss.dest_text = trip["origin_name"][:MAX_NAME_LEN], trip["dest_name"][:MAX_NAME_LEN]
        ss.route_ver += 1
        ss.search_open = False
        if ss.time_mode == "Now" and age > timedelta(minutes=20) and not ss.calibration:
            return "stale"
        return "ok"
    except Exception:  # noqa: BLE001 - a corrupt snapshot must never break the app
        return None


# ---------------------------------------------------------------------- search
def _remember(name, ll):
    lat, lon = ll.split(",")
    item = {"SEARCHVAL": name, "POSTAL": "", "LATITUDE": lat, "LONGITUDE": lon, "SOURCE": "RECENT"}
    ss.recents = [item] + [r for r in ss.recents if r["SEARCHVAL"] != name][:5]
    return item


STUB_WALK_M = 150  # walks this short at the via point are just stepping through the station


def _join_legs(a: list[dict], b: list[dict], via_name: str) -> list[dict]:
    a, b = [dict(x) for x in a], [dict(x) for x in b]
    if a and a[-1]["mode"] == "WALK" and a[-1].get("dist_m", 0) <= STUB_WALK_M and len(a) > 1:
        a.pop()
    if b and b[0]["mode"] == "WALK" and b[0].get("dist_m", 0) <= STUB_WALK_M and len(b) > 1:
        b.pop(0)
    if b and b[0]["from_name"] == "Origin":
        b[0]["from_name"] = a[-1]["to_name"] if a else via_name
    return a + b


def _via_options(start_ll, end_ll, dname, via, ref, fresh, rain) -> list[dict]:
    """Routes that go through a chosen place: origin -> via, then via -> destination.
    Lets you insist on e.g. 'ride the DTL then the NEL to Farrer Park' (a covered
    link to the mall) when OneMap's own ranking never offers it."""
    via_ll, via_name = f"{via['LATITUDE']},{via['LONGITUDE']}", via["SEARCHVAL"]
    first = [
        o
        for o in (
            parse_itinerary(it, via_name)
            for it in clients.fetch_routes(start_ll, via_ll, ref, False, fresh=fresh, rain=rain)
        )
        if o["legs"]
    ][:3]
    out = []
    for fo in first:
        mins = sum(lg["duration"] + lg.get("wait", 0) for lg in fo["legs"])
        ref2 = ref + timedelta(minutes=mins)
        second = [
            o
            for o in (
                parse_itinerary(it, dname)
                for it in clients.fetch_routes(via_ll, end_ll, ref2, False, fresh=fresh, rain=rain)
            )
            if o["legs"]
        ][:2]
        for so in second:
            fares = [float(x) for x in (fo.get("fare"), so.get("fare")) if x]
            out.append(
                {
                    "legs": _join_legs(fo["legs"], so["legs"], via_name),
                    "fare": f"{sum(fares):.2f}" if fares else None,
                    "walk_m": fo.get("walk_m", 0) + so.get("walk_m", 0),
                }
            )
    return out


def run_search(start_ll, end_ll, oname, dname, *, fresh=False, via=None):
    """Fetch + parse + rank routes and publish them to session state.
    Returns (ok, message)."""
    a, b = parse_coord(start_ll), parse_coord(end_ll)
    if not a or not b:
        return False, "Those points aren't in Singapore."
    if distance_m(a, b) < 50:
        return False, "Start and destination are the same place."
    now = now_sgt()
    mode = mode_code()
    ref = current_ref_dt(now)
    arrive_by = mode == "arr"
    note = None
    rain = bool(ss.get("rain_mode"))
    try:
        with st.spinner("Finding routes & syncing live buses…"):
            if via:
                options = _via_options(start_ll, end_ll, dname, via, ref, fresh, rain)
                itins = options
            else:
                itins = clients.fetch_routes(start_ll, end_ll, ref, arrive_by, fresh=fresh, rain=rain)
            if not via and not itins and arrive_by:
                itins = clients.fetch_routes(start_ll, end_ll, ref, False, fresh=fresh, rain=rain)
                note = "OneMap had no arrive-by results, so these are depart-at routes re-timed for your target."
    except clients.OneMapAuthError as e:
        return False, f"OneMap login problem: {redact(e)}"
    except Exception as e:  # noqa: BLE001
        return False, f"Routing service error: {redact(e)}"
    if not itins:
        return (
            False,
            "No public-transport route found between these two places. Check both spots, or try a different time.",
        )

    from .config import MAX_CANDIDATES

    if not via:
        options = [o for o in (parse_itinerary(it, dname) for it in itins) if o["legs"]]
    if not options:
        return False, "Couldn't build a usable route for these places. Try nearby stations instead."
    c = cfg()

    # Warm live bus data for every candidate in parallel before ranking.
    clients.prefetch_bus_stops(lg["stop_code"] for o in options for lg in o["legs"] if lg["mode"] == "BUS")

    def _key(o):
        p = plan_trip(o["legs"], c, ref, mode, now)
        return route_score(p, o["legs"], c)[0], p["total"]

    options.sort(key=_key)
    options = options[:MAX_CANDIDATES]

    sid = uuid.uuid4().hex[:12]
    ss.trip = {
        "sid": sid,
        "origin_name": oname,
        "dest_name": dname,
        "start_ll": start_ll,
        "end_ll": end_ll,
        "via_name": via["SEARCHVAL"] if via else "",
        "options": options,
    }
    ss.selected = 0
    ss.active_legs = copy.deepcopy(options[0]["legs"])
    ss.calibration = None
    ss.route_ver += 1
    ss.search_open = False
    ss.origin_pick = _remember(oname, start_ll)
    ss.dest_pick = _remember(dname, end_ll)

    params = {
        "s": start_ll,
        "e": end_ll,
        "fn": oname[:MAX_NAME_LEN],
        "tn": dname[:MAX_NAME_LEN],
        "m": mode,
        "r": "0",
        "sid": sid,
    }
    if mode != "now":
        params["t"] = ss.trip_time.strftime("%H:%M")
    st.query_params.from_dict(params)
    return True, note


def restore_from_url(qp) -> None:
    """Snapshot first (exact state), then a plain re-plan from the URL's s/e."""
    if ss.trip is not None or ss.get("_restore_done"):
        return
    ss._restore_done = True
    status = load_snapshot(qp.get("sid"))
    if status == "stale":
        t = ss.trip
        run_search(t["start_ll"], t["end_ll"], t["origin_name"], t["dest_name"])
    elif status is None:
        s, e = parse_coord(qp.get("s")), parse_coord(qp.get("e"))
        if s and e:  # validated: never forward raw URL text to an API
            ok, _ = run_search(
                f"{s[0]},{s[1]}",
                f"{e[0]},{e[1]}",
                (qp.get("fn") or "Origin")[:MAX_NAME_LEN],
                (qp.get("tn") or "Destination")[:MAX_NAME_LEN],
            )
            if ok:
                try:
                    r_idx = max(0, min(int(qp.get("r", "0")), len(ss.trip["options"]) - 1))
                except ValueError:
                    r_idx = 0
                ss.selected = r_idx
                ss.active_legs = copy.deepcopy(ss.trip["options"][r_idx]["legs"])
                st.query_params["r"] = str(r_idx)


def find_places(side, q):
    pick = ss.get(f"{side}_pick")
    if pick and pick["SEARCHVAL"] == q:
        return [pick]
    for name, item in favourites().items():
        if name.lower() == q.lower():
            return [item]
    return clients.search_places(q)


# ------------------------------------------------- callbacks (run pre-script)
def on_mode():
    if ss.time_mode is None:  # segmented control was de-selected
        ss.time_mode = ss._mode_last
        return
    if ss._mode_last == "Now" and ss.time_mode != "Now":
        n = now_sgt()
        ss.trip_time = time(n.hour, n.minute)
    ss._mode_last = ss.time_mode


def on_quick(side):
    key = f"{side}_quick_{ss.quick_ver}"
    item = (ss.get("_quick_map") or {}).get(ss.get(key))
    if item:
        ss[f"{side}_text"] = item["SEARCHVAL"]
        ss[f"{side}_pick"] = item
    ss.quick_ver += 1


def on_swap():
    ss.origin_text, ss.dest_text = ss.dest_text, ss.origin_text
    ss.origin_pick, ss.dest_pick = ss.dest_pick, ss.origin_pick


def on_edit_search():
    ss.search_open = True
    if ss.trip:
        ss.origin_text, ss.dest_text = ss.trip["origin_name"], ss.trip["dest_name"]


def on_quick_trip(a: dict, b: dict):
    """One-tap trip between two favourites/recents; the main script runs it."""
    ss.origin_text, ss.dest_text = a["SEARCHVAL"], b["SEARCHVAL"]
    ss.origin_pick, ss.dest_pick = a, b
    ss.time_mode = ss._mode_last = "Now"
    ss._pending = (
        f"{a['LATITUDE']},{a['LONGITUDE']}",
        f"{b['LATITUDE']},{b['LONGITUDE']}",
        a["SEARCHVAL"],
        b["SEARCHVAL"],
    )


def on_return_trip():
    t = ss.trip
    if t:
        ss.time_mode = ss._mode_last = "Now"
        ss._pending = (t["end_ll"], t["start_ll"], t["dest_name"], t["origin_name"])

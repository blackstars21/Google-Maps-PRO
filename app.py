"""
SG Transit — a personal, door-to-door journey planner for Singapore.

What it does
    • Plans public-transport trips with OneMap (SLA) routing, then layers on the
      things OneMap doesn't model: MRT station entry/exit/interchange walking time,
      your own walking pace, optional bike legs, and LIVE LTA bus arrivals.
    • Three timing modes: Now (live — the plan follows the clock), Leave at, Arrive by.
    • "Arrive by" works backwards against live buses, so the leave time it shows
      lines up with a real bus.
    • Every view is a URL: bookmark a trip (e.g. Home → Work in "Now" mode) and
      it opens live.

Secrets (.streamlit/secrets.toml)
    ONEMAP_EMAIL    = "you@example.com"
    ONEMAP_PASSWORD = "..."
    LTA_ACCOUNT_KEY = "..."

    # Optional quick-pick places (shown as chips under From / To)
    [favourites]
    Home = "1.3521,103.8198"
    Work = "1.2789,103.8536"

Requirements: streamlit>=1.40, requests (pydeck ships with Streamlit).
"""

from __future__ import annotations

import copy
import hashlib
import html
import inspect
import json
import math
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests
import streamlit as st
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SGT = ZoneInfo("Asia/Singapore")
LIVE_WINDOW = timedelta(minutes=45)      # live LTA data is only meaningful near "now"
AUTO_REFRESH_SECONDS = 30
SNAPSHOT_DIR = "/tmp/sg_transit"
SNAPSHOT_MAX_AGE = timedelta(hours=12)
MAX_OPTIONS = 3
COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
SID_RE = re.compile(r"^[a-f0-9]{8,32}$")

st.set_page_config(
    page_title="SG Transit",
    page_icon="🚇",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# =====================================================================
# STATIC DATA
# =====================================================================
# Minutes from street to platform (and back) per station, by depth/complexity tier.
_MRT_TIERS = {
    1: [
        "jurong east", "bukit batok", "bukit gombak", "choa chu kang", "yew tee",
        "kranji", "marsiling", "admiralty", "sembawang", "canberra", "yishun",
        "khatib", "yio chu kang", "ang mo kio", "pasir ris", "simei",
        "tanah merah", "bedok", "kembangan", "eunos", "aljunied", "kallang",
        "redhill", "queenstown", "commonwealth", "dover", "clementi",
        "chinese garden", "lakeside", "boon lay", "pioneer", "joo koon",
        "gul circle", "tuas crescent", "tuas west road", "tuas link",
    ],
    2: [
        "bishan", "braddell", "toa payoh", "novena", "somerset", "city hall",
        "raffles place", "marina south pier", "paya lebar", "lavender",
        "tanjong pagar", "tiong bahru", "buona vista", "expo", "clarke quay",
        "farrer park", "boon keng", "potong pasir", "woodleigh", "kovan",
        "hougang", "buangkok", "sengkang", "punggol", "punggol coast",
        "nicoll highway", "stadium", "mountbatten", "dakota", "tai seng",
        "bartley", "lorong chuan", "marymount", "farrer road", "holland village",
        "one-north", "kent ridge", "haw par villa", "pasir panjang",
        "labrador park", "telok blangah", "keppel", "telok ayer", "jalan besar",
        "bendemeer", "geylang bahru", "mattar", "ubi", "kaki bukit",
        "bedok north", "bedok reservoir", "tampines west", "tampines east",
        "upper changi", "xilin", "woodlands north", "woodlands",
        "woodlands south", "springleaf", "lentor", "mayflower", "upper thomson",
        "tanjong rhu", "katong park", "tanjong katong", "marine parade",
        "marine terrace", "siglap", "bayshore", "bedok south",
    ],
    3: [
        "newton", "marina bay", "tampines", "bugis", "changi airport",
        "harbourfront", "little india", "serangoon", "esplanade", "macpherson",
        "caldecott", "botanic gardens", "cantonment", "prince edward road",
        "bayfront", "bukit panjang", "cashew", "hillview", "hume",
        "beauty world", "king albert park", "sixth avenue", "tan kah kee",
        "stevens", "rochor", "downtown", "fort canning", "sungei bedok",
        "bright hill", "napier", "orchard boulevard", "great world", "havelock",
        "maxwell", "shenton way", "gardens by the bay",
    ],
    4: [
        "bencoolen", "promenade", "bras basah", "chinatown", "dhoby ghaut",
        "outram park", "orchard",
    ],
}
STATION_BUFFERS = {f"{stn} mrt": mins for mins, names in _MRT_TIERS.items() for stn in names}

STATION_INTERCHANGE_BUFFERS = {
    "city hall mrt": 1, "raffles place mrt": 1, "bayfront mrt": 1, "tanah merah mrt": 1,
    "jurong east mrt": 2, "bishan mrt": 3, "paya lebar mrt": 3, "buona vista mrt": 3,
    "harbourfront mrt": 3, "little india mrt": 3, "stevens mrt": 3, "macpherson mrt": 3,
    "caldecott mrt": 3, "expo mrt": 3, "sungei bedok mrt": 3, "woodlands mrt": 3,
    "promenade mrt": 3, "botanic gardens mrt": 4, "bugis mrt": 4, "chinatown mrt": 4,
    "marina bay mrt": 4, "newton mrt": 4, "orchard mrt": 4, "serangoon mrt": 4,
    "bukit panjang mrt": 4, "dhoby ghaut mrt": 5, "outram park mrt": 5, "tampines mrt": 5,
}

PRESERVE_UPPER = {
    "MRT", "LRT", "SUTD", "NUS", "NTU", "SMU", "SIT", "SUSS", "ITE",
    "SGH", "NUH", "KKH", "TTSH", "CGH", "KTPH", "SKH", "NTFGH",
    "CBD", "SAF", "SAFRA", "CMPB", "HDB", "URA", "LTA", "ICA", "CPF",
    "AMK", "CCK", "JE", "BKE", "PIE", "ECP", "AYE", "CTE", "SLE", "TPE",
    "HQ", "II", "III", "IV", "V2", "BLK",
}

MODE_STYLE = {
    "WALK": {"icon": "🚶", "color": "#22C55E", "name": "Walk"},
    "BIKE": {"icon": "🚲", "color": "#14B8A6", "name": "Cycle"},
    "BUS": {"icon": "🚌", "color": "#F59E0B", "name": "Bus"},
    "SUBWAY": {"icon": "🚇", "color": "#3B82F6", "name": "MRT"},
    "TRAM": {"icon": "🚊", "color": "#8B5CF6", "name": "LRT"},
}
RAIL = ("SUBWAY", "TRAM")
TRANSIT = ("BUS", "SUBWAY", "TRAM")

MRT_LINE_COLORS = {
    "NS": "#D42E12", "EW": "#009645", "CG": "#009645", "NE": "#9900AA",
    "CC": "#FA9E0D", "CE": "#FA9E0D", "DT": "#005EC4", "TE": "#9D5B25",
    "BP": "#748477", "SK": "#748477", "PG": "#748477",
}

LOAD_LABELS = {"SEA": "🟢 Seats", "SDA": "🟡 Standing", "LSD": "🔴 Crowded"}
BUS_TYPES = {"SD": "Single deck", "DD": "Double deck", "BD": "Bendy"}

DEFAULTS = {
    "walk_speed": 1.10,
    "bike_speed": 12.5,
    "bike_lock_min": 2,
    "use_station_buffers": True,
    "extra_buffer": 0,
    "hassle_weight": 1.0,
}


# =====================================================================
# SMALL HELPERS
# =====================================================================
def esc(x) -> str:
    """HTML-escape anything that goes into unsafe_allow_html markup."""
    return html.escape(str(x), quote=True)


def now_sgt() -> datetime:
    return datetime.now(SGT)


def hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def minutes_between(a: datetime, b: datetime) -> int:
    return round((b - a).total_seconds() / 60)


def secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:  # no secrets file at all
        return default


def parse_hhmm(s):
    if not s or ":" not in str(s):
        return None
    try:
        hh, mm = map(int, str(s).split(":")[:2])
        return time(hh, mm)
    except ValueError:
        return None


def resolve_ref_dt(t: time, now: datetime) -> datetime:
    """Attach a date to a clock time. A time well in the past means tomorrow
    (e.g. planning 'arrive by 00:30' at 23:40)."""
    dt = datetime.combine(now.date(), t, tzinfo=SGT)
    if dt < now - timedelta(hours=3):
        dt += timedelta(days=1)
    return dt


def fmt_rel_mins(mins: int) -> str:
    if mins <= 0:
        return "now"
    if mins < 60:
        return f"in {mins}m"
    h, m = divmod(mins, 60)
    return f"in {h}h {m}m" if m else f"in {h}h"


def clean_stop_name(raw_name) -> str:
    if not raw_name:
        return ""
    s = str(raw_name).strip()
    if s.upper() in ("ORIGIN", "DESTINATION"):
        return s.title()
    s_upper = s.upper()
    if s_upper.endswith(" MRT STATION"):
        return s[: -len(" MRT STATION")].title() + " MRT"
    if s_upper.endswith(" LRT STATION"):
        return s[: -len(" LRT STATION")].title() + " LRT"
    tokens = []
    for tok in s.split():
        bare = re.sub(r"[^A-Za-z0-9]", "", tok).upper()
        tokens.append(tok.upper() if bare in PRESERVE_UPPER else tok.title())
    return " ".join(tokens)


def lookup_station_buffer(cleaned_name: str, mode: str) -> int:
    key = cleaned_name.lower().strip()
    if key in STATION_BUFFERS:
        return STATION_BUFFERS[key]
    return 1 if mode == "TRAM" or key.endswith(" lrt") else 2


def get_line_color(route_code, default_color):
    prefix = "".join(ch for ch in str(route_code).upper() if ch.isalpha())[:2]
    return MRT_LINE_COLORS.get(prefix, default_color)


def hex_to_rgb(h: str):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def compute_cycle_minutes(dist_m, bike_speed_kmh, bike_lock_min) -> int:
    if dist_m <= 0:
        return 1
    ride_min = (dist_m / 1000.0) / max(5.0, bike_speed_kmh) * 60.0
    light_min = (dist_m / 350.0) * 0.5  # ~30 s of lights every 350 m
    return max(1, round(ride_min + light_min + bike_lock_min))


def decode_polyline(encoded: str):
    """Google encoded-polyline → [[lon, lat], ...] (pydeck order)."""
    pts, idx, lat, lng = [], 0, 0, 0
    try:
        while idx < len(encoded):
            for which in (0, 1):
                shift = result = 0
                while True:
                    b = ord(encoded[idx]) - 63
                    idx += 1
                    result |= (b & 0x1F) << shift
                    shift += 5
                    if b < 0x20:
                        break
                delta = ~(result >> 1) if result & 1 else result >> 1
                if which == 0:
                    lat += delta
                else:
                    lng += delta
            pts.append([lng / 1e5, lat / 1e5])
    except IndexError:
        pass
    return pts


_STRETCH_CACHE: dict = {}


def stretch(fn) -> dict:
    """Full-width kwargs that work across Streamlit versions
    (`width="stretch"` on new releases, `use_container_width=True` on older)."""
    name = getattr(fn, "__qualname__", repr(fn))
    if name not in _STRETCH_CACHE:
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            params = {}
        if "width" in params:
            _STRETCH_CACHE[name] = {"width": "stretch"}
        elif "use_container_width" in params:
            _STRETCH_CACHE[name] = {"use_container_width": True}
        else:
            _STRETCH_CACHE[name] = {}
    return _STRETCH_CACHE[name]


# =====================================================================
# HTTP + API LAYER
# Cached functions RAISE on failure so errors are never cached.
# =====================================================================
@st.cache_resource
def http() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=2, backoff_factor=0.4,
        status_forcelist=(502, 503, 504),
        allowed_methods=frozenset({"GET"}),
    )
    adapter = HTTPAdapter(pool_connections=10, pool_maxsize=20, max_retries=retry)
    s.mount("https://", adapter)
    s.headers["User-Agent"] = "SGTransit/2.0 (personal journey planner)"
    return s


class OneMapAuthError(RuntimeError):
    pass


@st.cache_data(ttl=20 * 3600, show_spinner=False)
def _onemap_token() -> str:
    email, password = secret("ONEMAP_EMAIL"), secret("ONEMAP_PASSWORD")
    if not email or not password:
        raise OneMapAuthError("Missing ONEMAP_EMAIL or ONEMAP_PASSWORD in Streamlit secrets.")
    r = http().post(
        "https://www.onemap.gov.sg/api/auth/post/getToken",
        json={"email": email, "password": password},
        timeout=10,
    )
    r.raise_for_status()
    tok = r.json().get("access_token")
    if not tok:
        raise OneMapAuthError("OneMap returned no access token — check your credentials.")
    return tok


def onemap_token():
    try:
        return _onemap_token(), None
    except Exception as e:
        return None, f"OneMap authentication failed: {e}"


def _onemap_request(token, path, params, timeout):
    """Plain request (safe to call from worker threads)."""
    r = http().get(
        f"https://www.onemap.gov.sg{path}",
        headers={"Authorization": token},
        params=params,
        timeout=timeout,
    )
    if r.status_code in (401, 403):
        raise OneMapAuthError("OneMap token was rejected.")
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=600, show_spinner=False)
def search_places(query: str, token: str):
    q = query.strip()
    if not q:
        return []

    m = COORD_RE.match(q)
    if m:
        lat, lon = m.group(1), m.group(2)
        return [{"SEARCHVAL": f"Pinned location ({lat}, {lon})", "POSTAL": "GPS",
                 "LATITUDE": lat, "LONGITUDE": lon, "SOURCE": "GPS"}]

    results, seen = [], set()

    def _add(item):
        try:
            key = (item["SEARCHVAL"].lower().strip(),
                   round(float(item["LATITUDE"]), 3), round(float(item["LONGITUDE"]), 3))
        except (TypeError, ValueError):
            return
        if key not in seen:
            seen.add(key)
            results.append(item)

    if token:
        try:
            data = _onemap_request(
                token, "/api/common/elastic/search",
                {"searchVal": q, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1}, 8,
            )
            for r in data.get("results", [])[:6]:
                _add({"SEARCHVAL": r.get("SEARCHVAL", ""), "POSTAL": r.get("POSTAL", "NIL"),
                      "LATITUDE": r.get("LATITUDE", ""), "LONGITUDE": r.get("LONGITUDE", ""),
                      "SOURCE": "OneMap"})
        except Exception:
            pass

    if len(results) < 4:
        try:
            resp = http().get(
                "https://photon.komoot.io/api/",
                params={"q": q, "lat": 1.3521, "lon": 103.8198,
                        "bbox": "103.6,1.15,104.1,1.48", "limit": 6},
                timeout=6,
            )
            resp.raise_for_status()
            for feat in resp.json().get("features", []):
                coords = feat.get("geometry", {}).get("coordinates", [])
                props = feat.get("properties", {})
                if len(coords) < 2:
                    continue
                lon, lat = float(coords[0]), float(coords[1])
                if not (1.15 <= lat <= 1.48 and 103.6 <= lon <= 104.1):
                    continue
                name = props.get("name") or props.get("street") or ""
                if not name:
                    continue
                street = props.get("street", "")
                label = f"{name} · {street}" if street and street.lower() not in name.lower() else name
                _add({"SEARCHVAL": label, "POSTAL": props.get("postcode") or "OSM",
                      "LATITUDE": str(lat), "LONGITUDE": str(lon), "SOURCE": "OSM"})
        except Exception:
            pass

    if not results:
        try:
            resp = http().get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": q, "format": "json", "countrycodes": "sg", "limit": 5},
                timeout=6,
            )
            resp.raise_for_status()
            for item in resp.json():
                parts = [p.strip() for p in item.get("display_name", "").split(",")[:2]]
                _add({"SEARCHVAL": " · ".join(parts), "POSTAL": "OSM",
                      "LATITUDE": str(item["lat"]), "LONGITUDE": str(item["lon"]), "SOURCE": "OSM"})
        except Exception:
            pass

    return results[:8]


@st.cache_data(ttl=120, show_spinner=False)
def fetch_onemap_routes(start_ll, end_ll, date_str, time_str, arrive_by, max_walk=2500):
    token, err = onemap_token()
    if not token:
        raise OneMapAuthError(err)

    def _query(pt_mode):
        params = {
            "start": start_ll, "end": end_ll, "routeType": "pt",
            "date": date_str, "time": time_str, "mode": pt_mode,
            "maxWalkDistance": str(max_walk), "numItineraries": "3",
        }
        if arrive_by:
            params["arriveBy"] = "true"
        data = _onemap_request(token, "/api/public/routingsvc/route", params, 15)
        return data.get("plan", {}).get("itineraries", [])

    batches, errors = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(_query, m) for m in ("TRANSIT", "RAIL", "BUS")]
        for f in futures:
            try:
                batches.append(f.result())
            except Exception as e:
                errors.append(e)
    if errors and not any(batches):
        raise errors[0]

    combined, seen = [], set()
    for itins in batches:
        for itin in itins:
            sig = tuple(
                (lg.get("mode"), lg.get("routeShortName") or lg.get("route") or "")
                for lg in itin.get("legs", [])
                if str(lg.get("mode", "")).upper() != "WALK"
            )
            if sig not in seen:
                seen.add(sig)
                combined.append(itin)
    return combined


@st.cache_data(ttl=25, show_spinner=False)
def _lta_stop(stop_code: str):
    key = secret("LTA_ACCOUNT_KEY")
    if not key:
        raise RuntimeError("Missing LTA_ACCOUNT_KEY in Streamlit secrets.")
    r = http().get(
        "https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival",
        headers={"AccountKey": key, "accept": "application/json"},
        params={"BusStopCode": stop_code},
        timeout=6,
    )
    r.raise_for_status()
    out = {}
    for svc in r.json().get("Services", []):
        svc_no = str(svc.get("ServiceNo", "")).strip()
        arrivals = []
        for slot in ("NextBus", "NextBus2", "NextBus3"):
            bus = svc.get(slot) or {}
            eta_str = bus.get("EstimatedArrival", "")
            if eta_str:
                arrivals.append({
                    "eta": datetime.fromisoformat(eta_str).astimezone(SGT),
                    "load": bus.get("Load", ""),
                    "type": bus.get("Type", ""),
                    "wab": bus.get("Feature", "") == "WAB",
                })
        if svc_no and arrivals:
            arrivals.sort(key=lambda x: x["eta"])
            out[svc_no] = arrivals
    return out


def lta_stop(stop_code):
    if not stop_code:
        return None, "No bus stop code."
    try:
        return _lta_stop(str(stop_code).strip()), None
    except Exception as e:
        return None, f"LTA DataMall error: {e}"


def lta_service(stop_code, service_no):
    stop_map, err = lta_stop(stop_code)
    if stop_map is None:
        return None, err
    return stop_map.get(str(service_no).strip(), []), None


@st.cache_data(ttl=180, show_spinner=False)
def fetch_train_alerts():
    """Returns (affected_segments, advisory_messages). Never raises."""
    key = secret("LTA_ACCOUNT_KEY")
    if not key:
        return [], []
    try:
        r = http().get(
            "https://datamall2.mytransport.sg/ltaodataservice/TrainServiceAlerts",
            headers={"AccountKey": key, "accept": "application/json"},
            timeout=5,
        )
        if r.status_code != 200:
            return [], []
        val = r.json().get("value", {}) or {}
        msgs = [m.get("Content", "") for m in (val.get("Message") or []) if m.get("Content")]
        segs = []
        if val.get("Status") == 2:  # 1 = normal, 2 = disrupted
            for seg in val.get("AffectedSegments") or []:
                segs.append({
                    "line": str(seg.get("Line", "")).upper()[:2],
                    "direction": seg.get("Direction", ""),
                    "stations": seg.get("Stations", ""),
                    "shuttle": seg.get("FreeMRTShuttle", "") or seg.get("FreePublicBus", ""),
                })
        return segs, msgs
    except Exception:
        return [], []


# =====================================================================
# PARSING (OneMap itinerary → our leg model)
# =====================================================================
def _ll(obj) -> str:
    lat, lon = obj.get("lat"), obj.get("lon")
    return f"{lat},{lon}" if lat is not None and lon is not None else ""


def parse_itinerary(itin, dest_label=""):
    legs = []
    raw_legs = itin.get("legs", [])
    clean_dest = clean_stop_name(dest_label) if dest_label else "Destination"

    for i, lg in enumerate(raw_legs):
        mode = str(lg.get("mode", "WALK")).upper()
        if mode not in MODE_STYLE:
            mode = "SUBWAY" if "RAIL" in mode else "WALK"

        dur_min = max(1, round(lg.get("duration", 60) / 60))
        dist_m = round(lg.get("distance", 0))
        from_obj, to_obj = lg.get("from", {}) or {}, lg.get("to", {}) or {}
        from_name = clean_stop_name(from_obj.get("name", "Origin"))
        to_name = clean_stop_name(to_obj.get("name", "Destination"))
        if to_name == "Destination" and clean_dest:
            to_name = clean_dest
        if from_name == "Origin" and i > 0 and legs:
            from_name = legs[-1]["to_name"]

        # Skip redundant stub walks (<=120 m) into/out of the same rail station.
        if mode == "WALK" and dist_m <= 120:
            if i == len(raw_legs) - 1 and legs and legs[-1]["mode"] in RAIL:
                if legs[-1]["to_name"].lower() == to_name.lower():
                    continue
            if i == 0 and len(raw_legs) > 1 and str(raw_legs[1].get("mode", "")).upper() in RAIL:
                nxt_from = clean_stop_name((raw_legs[1].get("from") or {}).get("name", ""))
                if nxt_from.lower() == from_name.lower():
                    continue

        stop_code = from_obj.get("stopCode", "") or ""
        to_stop_code = to_obj.get("stopCode", "") or ""
        route_short = lg.get("routeShortName") or lg.get("route") or ""
        inter_stops = lg.get("intermediateStops", []) or []
        num_stops = len(inter_stops) + 1 if mode in TRANSIT else 0

        stops = []
        if mode in TRANSIT:
            leg_start_ms, leg_end_ms = lg.get("startTime", 0), lg.get("endTime", 0)
            nodes = [{"name": from_name, "code": stop_code, "ts": leg_start_ms}]
            for s in inter_stops:
                nodes.append({"name": clean_stop_name(s.get("name", "Stop")),
                              "code": s.get("stopCode", ""),
                              "ts": s.get("arrival") or s.get("departure") or 0})
            nodes.append({"name": to_name, "code": to_stop_code, "ts": leg_end_ms})
            hops = max(1, len(nodes) - 1)
            for n_i, node in enumerate(nodes):
                if leg_end_ms > node["ts"] > 0:
                    rem = max(0, round((leg_end_ms - node["ts"]) / 60000))
                else:
                    rem = max(0, round(dur_min * (hops - n_i) / hops))
                label = f"{node['name']} ({node['code']})" if mode == "BUS" and node["code"] else node["name"]
                stops.append({"name": label, "rem_min": rem})

        entry_buf = exit_buf = 0
        if mode in RAIL:
            entry_buf = lookup_station_buffer(from_name, mode)
            exit_buf = lookup_station_buffer(to_name, mode)

        wait_min = 0
        if legs and mode in TRANSIT:
            prev_end = raw_legs[i - 1].get("endTime", 0)
            cur_start = lg.get("startTime", 0)
            if cur_start > prev_end > 0:
                wait_min = max(0, round((cur_start - prev_end) / 60000))

        if mode == "WALK":
            title, subtitle = f"Walk to {to_name}", f"{dist_m} m"
        elif mode == "BUS":
            f_txt = f"{from_name} ({stop_code})" if stop_code else from_name
            t_txt = f"{to_name} ({to_stop_code})" if to_stop_code else to_name
            title, subtitle = f"{f_txt} → {t_txt}", f"{num_stops} stops"
        else:
            title, subtitle = f"{from_name} → {to_name}", f"{num_stops} stops"

        legs.append({
            "mode": mode, "title": title, "subtitle": subtitle, "route": route_short,
            "from_name": from_name, "to_name": to_name,
            "from_ll": _ll(from_obj), "to_ll": _ll(to_obj),
            "stop_code": stop_code, "to_stop_code": to_stop_code,
            "dist_m": dist_m, "num_stops": num_stops, "stops": stops,
            "duration": dur_min, "wait": wait_min,
            "headway": 10 if mode == "BUS" else (5 if mode in RAIL else 0),
            "entry_buf": entry_buf, "exit_buf": exit_buf,
            "geom": (lg.get("legGeometry") or {}).get("points", ""),
            "use_bike": False, "picked_eta": None,
        })

    fare = itin.get("fare")
    try:
        fare = f"{float(fare):.2f}" if fare not in (None, "") else None
    except (TypeError, ValueError):
        fare = None
    return {
        "legs": legs,
        "fare": fare,
        "walk_m": round(itin.get("walkDistance", 0) or 0),
    }


# =====================================================================
# JOURNEY ENGINE — the single source of truth for every number on screen.
# (Ranking, hero cards, timeline and arrive-by all call simulate().)
# =====================================================================
def is_internal_rail_walk(legs, i) -> bool:
    """A short paid-area WALK between two rail legs at the same interchange."""
    if i <= 0 or i >= len(legs) - 1:
        return False
    prev_lg, cur, nxt = legs[i - 1], legs[i], legs[i + 1]
    if cur["mode"] != "WALK" or prev_lg["mode"] not in RAIL or nxt["mode"] not in RAIL:
        return False
    same = prev_lg["to_name"].lower().strip() == nxt["from_name"].lower().strip()
    return same or cur.get("dist_m", 0) <= 180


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


def select_bus_window(arrivals, reach_dt):
    """Earlier / Most likely / Next (/ Following) buses around the time you reach
    the stop, projecting beyond LTA's 3 live buses using the observed headway."""
    if not arrivals:
        return [], False
    gaps = [(b["eta"] - a["eta"]) for a, b in zip(arrivals, arrivals[1:])]
    gaps = [g for g in gaps if g.total_seconds() >= 120]
    headway = sorted(gaps)[len(gaps) // 2] if gaps else timedelta(minutes=12)

    ext = [{**b, "est": False} for b in arrivals]
    all_before = all(b["eta"] < reach_dt for b in ext)
    while ext[-1]["eta"] < reach_dt and len(ext) < 15:
        ext.append({"eta": ext[-1]["eta"] + headway, "load": "", "type": "", "wab": False, "est": True})

    tolerance = timedelta(seconds=30)
    likely_idx = next((i for i, b in enumerate(ext) if b["eta"] >= reach_dt - tolerance), None)
    if likely_idx is None:  # (fixes a StopIteration crash in the original)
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


def resolve_bus(leg, reach_dt, live):
    """Wait (min) at a bus stop + live info. A bus the user picked by hand is
    stored as an absolute ETA, so it stays correct as the clock moves."""
    window, all_before = [], False
    if live and leg.get("stop_code") and leg.get("route"):
        arrivals, _ = lta_service(leg["stop_code"], leg["route"])
        if arrivals:
            window, all_before = select_bus_window(arrivals, reach_dt)

    picked = leg.get("picked_eta")
    if picked:
        eta = datetime.fromisoformat(picked)
        if eta >= reach_dt - timedelta(minutes=1):
            nxt = next((w["bus"]["eta"] for w in window if w["bus"]["eta"] > eta + timedelta(minutes=1)), None)
            return max(0, minutes_between(reach_dt, eta)), {
                "eta": eta, "next_eta": nxt, "load": "", "type": "", "est": False,
                "live": False, "picked": True, "window": window, "all_before": all_before,
            }

    likely = next((w for w in window if w["is_likely"]), None)
    if likely:
        b = likely["bus"]
        i = window.index(likely)
        nxt = window[i + 1]["bus"]["eta"] if i + 1 < len(window) else None
        return max(0, minutes_between(reach_dt, b["eta"])), {
            "eta": b["eta"], "next_eta": nxt, "load": b.get("load", ""), "type": b.get("type", ""),
            "est": b["est"], "live": not b["est"], "picked": False,
            "window": window, "all_before": all_before,
        }
    return int(leg.get("wait", 0)), None


def simulate(legs, start_dt, cfg, live, cal=None):
    """Walk the journey forward from start_dt and build the full timeline."""
    start_idx = 0
    if cal:
        start_idx = cal["leg_idx"]
        start_dt = datetime.fromisoformat(cal["cal_dt"])

    blocks = []
    state = {"cursor": start_dt}
    move_total = wait_total = worst_extra = 0
    slack = None
    seen_transit = False
    use_buf = cfg["use_station_buffers"]

    def connector(icon, title, mins, color, kind):
        end = state["cursor"] + timedelta(minutes=mins)
        blocks.append({"type": "connector", "icon": icon, "title": title, "start": state["cursor"],
                       "end": end, "duration": mins, "color": color, "kind": kind})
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
            connector("🔄", f"Transfer at {leg['from_name']}", m, "#8B5CF6", "move")
            move_total += m
            continue

        # Station entry or same-platform interchange
        if use_buf and mode in RAIL and not is_cal:
            if prev_lg is not None and prev_lg["mode"] in RAIL:
                m = STATION_INTERCHANGE_BUFFERS.get(leg["from_name"].lower(), 3)
                if m > 0:
                    connector("🔄", f"Interchange at {leg['from_name']}", m, "#8B5CF6", "move")
                    move_total += m
            elif not (prev_lg is not None and is_internal_rail_walk(legs, i - 1)):
                m = int(leg.get("entry_buf", 0))
                if m > 0:
                    connector("🔽", f"Enter {leg['from_name']} → platform", m, "#64748B", "move")
                    move_total += m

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
                wait, bus = resolve_bus(leg, reach, live)
            elif mode in RAIL:
                wait = int(leg.get("wait", 0))
            else:
                wait = 0

        if mode in TRANSIT and not seen_transit and not is_cal and start_idx == 0:
            if bus and bus.get("live") and wait >= 1:
                slack = {"mins": wait, "eta": bus["eta"], "route": leg["route"],
                         "leave_by": start_dt + timedelta(minutes=wait)}
        if mode in TRANSIT:
            seen_transit = True

        if wait > 0:
            tag = " · live" if bus and bus.get("live") else (" · your pick" if bus and bus.get("picked") else "")
            connector("⏱️", f"Wait for {leg['route'] or MODE_STYLE[mode]['name']}{tag}", wait, "#94A3B8", "wait")
            wait_total += wait

        display_mode = "BIKE" if biked else mode
        style = MODE_STYLE[display_mode]
        color = get_line_color(leg["route"], style["color"]) if mode in RAIL else style["color"]
        badge = f"{style['icon']} {leg['route']}" if leg["route"] else f"{style['icon']} {style['name']}"
        start, end = state["cursor"], state["cursor"] + timedelta(minutes=move)
        blocks.append({
            "type": "leg", "leg_idx": i, "is_cal": is_cal, "mode": mode, "display_mode": display_mode,
            "route": leg["route"], "stop_code": leg.get("stop_code", ""), "reach": reach,
            "start": start, "end": end, "duration": move, "color": color, "badge": badge,
            "title": title, "sub": sub, "bus": bus,
        })
        state["cursor"] = end
        move_total += move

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
                    connector("🔼", f"Exit {leg['to_name']} → street", m, "#64748B", "move")
                    move_total += m

    if cfg["extra_buffer"] > 0:
        connector("🛡️", "Personal safety buffer", int(cfg["extra_buffer"]), "#78716C", "buffer")

    return {
        "start": start_dt, "arrive": state["cursor"],
        "total": minutes_between(start_dt, state["cursor"]),
        "move": move_total, "wait": wait_total, "buffer": int(cfg["extra_buffer"]),
        "worst_extra": worst_extra, "blocks": blocks, "slack": slack, "live": live,
        "late": False, "target": None,
    }


def plan_trip(legs, cfg, ref_dt, mode, now, cal=None):
    """mode: 'now' | 'dep' | 'arr'.
    Arrive-by binary-searches the latest departure that still makes the target
    with live buses (arrival is monotone in departure time)."""
    if cal:
        return simulate(legs, None, cfg, live=True, cal=cal)
    if mode != "arr":
        return simulate(legs, ref_dt, cfg, live=abs(ref_dt - now) <= LIVE_WINDOW)

    static = simulate(legs, ref_dt, cfg, live=False)
    guess = ref_dt - timedelta(minutes=static["total"])
    live = abs(guess - now) <= LIVE_WINDOW
    if not live:
        plan = simulate(legs, guess, cfg, live=False)
        plan["target"] = ref_dt
        return plan

    lo_dt = guess - timedelta(minutes=60)
    best = simulate(legs, lo_dt, cfg, live=True)
    if best["arrive"] > ref_dt:  # unreachable: show the earliest arrival leaving now
        best = simulate(legs, max(now.replace(second=0, microsecond=0), lo_dt), cfg, live=True)
        best.update(target=ref_dt, late=True)
        return best
    lo, hi = 0, max(0, minutes_between(lo_dt, ref_dt))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        p = simulate(legs, lo_dt + timedelta(minutes=mid), cfg, live=True)
        if p["arrive"] <= ref_dt:
            lo, best = mid, p
        else:
            hi = mid - 1
    best["target"] = ref_dt
    return best


def route_score(plan, legs, cfg):
    c_eff, n_tr = weighted_transfers(legs)
    penalty = cfg["hassle_weight"] * (1.5 * c_eff * c_eff + 1.5 * c_eff)
    return plan["total"] + penalty, n_tr


# ===================== UI =====================
# ---------------- DESIGN SYSTEM ----------------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
:root{
  --accent:#2563EB; --accent-2:#005EC4; --ok:#22C55E; --warn:#F59E0B;
  --surface:rgba(128,128,128,.06); --surface-2:rgba(128,128,128,.10);
  --line:rgba(128,128,128,.18); --line-2:rgba(128,128,128,.28);
  --r-lg:16px; --r-md:12px; --r-sm:9px;
}
html, body, [class*="css"] { font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,sans-serif; }
.block-container { padding-top:.8rem; padding-bottom:4rem; max-width:660px; }
#MainMenu, footer, header[data-testid="stHeader"] { visibility:hidden; height:0; }
.tnum { font-family:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace; font-variant-numeric:tabular-nums; }
.muted { opacity:.68; }

/* Keep columns side-by-side on phones (Streamlit stacks them below 640px) */
@media (max-width:640px){
  div[data-testid="stHorizontalBlock"]{ flex-wrap:nowrap !important; gap:.4rem !important; }
  div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
  div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{ min-width:0 !important; }
  .hero-time{ font-size:1.2rem !important; } .hero-main .hero-time{ font-size:1.45rem !important; }
}

/* Buttons */
button[kind="primary"]{
  background:linear-gradient(135deg,var(--accent-2) 0%,var(--accent) 100%) !important;
  border:1px solid rgba(96,165,250,.45) !important; color:#fff !important;
  box-shadow:0 4px 14px rgba(37,99,235,.28) !important;
}
button[kind="primary"]:hover{ filter:brightness(1.06); }
div[data-testid="stButton"] button, div[data-testid="stPopover"] button{ border-radius:11px !important; transition:all .15s ease; }
div[data-testid="stButton"] button p{ white-space:pre-wrap !important; line-height:1.3 !important; font-size:.8rem !important; font-weight:600 !important; }

/* Header */
.nav-bar{ display:flex; justify-content:space-between; align-items:center; padding:2px 2px 12px; }
.brand-wrap{ display:flex; align-items:center; gap:10px; }
.brand-icon{ width:36px; height:36px; border-radius:11px; background:linear-gradient(135deg,#005EC4 0%,#38BDF8 100%);
  display:flex; align-items:center; justify-content:center; font-size:1.1rem; box-shadow:0 4px 14px rgba(0,94,196,.3); }
.brand-title{ font-size:1.22rem; font-weight:800; letter-spacing:-.025em; line-height:1.1; }
.brand-sub{ font-size:.7rem; opacity:.6; font-weight:500; }
.live-pill{ display:inline-flex; align-items:center; gap:6px; padding:4px 10px; border-radius:999px;
  background:rgba(34,197,94,.12); border:1px solid rgba(34,197,94,.3); color:#22C55E; font-size:.72rem; font-weight:700; }
.pulse-dot{ width:7px; height:7px; border-radius:50%; background:#22C55E; animation:pulse 2s infinite; }
@keyframes pulse{ 0%{box-shadow:0 0 0 0 rgba(34,197,94,.55);} 70%{box-shadow:0 0 0 7px rgba(34,197,94,0);} 100%{box-shadow:0 0 0 0 rgba(34,197,94,0);} }

.now-chip{ display:flex; align-items:center; height:2.5rem; padding:0 12px; border-radius:var(--r-sm);
  background:rgba(34,197,94,.10); border:1px solid rgba(34,197,94,.28); color:#22C55E; font-size:.82rem; font-weight:700; }
.summary-bar{ background:var(--surface); border:1px solid var(--line); border-radius:var(--r-md); padding:8px 12px;
  font-size:.84rem; font-weight:600; display:flex; align-items:center; justify-content:space-between; gap:8px; min-height:2.5rem; }
.summary-bar .route-txt{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }

/* Hero */
.hero-grid{ display:grid; grid-template-columns:1fr 1.3fr 1fr; gap:8px; margin:8px 0 8px; }
.hero-card{ background:var(--surface); border:1px solid var(--line); border-radius:var(--r-lg); padding:11px 8px; text-align:center; }
.hero-main{ background:linear-gradient(180deg,rgba(37,99,235,.18) 0%,rgba(37,99,235,.05) 100%);
  border:1.5px solid rgba(59,130,246,.55); box-shadow:0 6px 22px rgba(37,99,235,.14); }
.hero-lbl{ font-size:.66rem; text-transform:uppercase; letter-spacing:.06em; opacity:.7; font-weight:700; }
.hero-time{ font-family:'JetBrains Mono',monospace; font-variant-numeric:tabular-nums; font-size:1.42rem; font-weight:700; letter-spacing:-.03em; margin:3px 0 1px; }
.hero-main .hero-time{ font-size:1.7rem; }
.hero-sub{ font-size:.72rem; opacity:.8; font-weight:600; }
.slack-pill{ display:flex; justify-content:space-between; align-items:center; gap:8px; padding:8px 12px; margin-bottom:8px;
  border-radius:var(--r-md); background:rgba(245,158,11,.10); border:1px solid rgba(245,158,11,.32); font-size:.8rem; font-weight:600; }
.split-bar-wrap{ background:var(--surface); border:1px solid var(--line); border-radius:var(--r-md); padding:9px 12px; margin-bottom:14px; }
.prop-bar{ display:flex; height:7px; border-radius:999px; overflow:hidden; gap:2px; margin-bottom:8px; background:var(--surface-2); }
.split-labels{ display:flex; justify-content:space-between; font-size:.74rem; opacity:.85; flex-wrap:wrap; gap:6px; }

/* Timeline */
.tl-item{ display:flex; gap:12px; position:relative; }
.tl-rail{ display:flex; flex-direction:column; align-items:center; width:18px; flex-shrink:0; }
.tl-dot{ width:11px; height:11px; border-radius:50%; margin-top:14px; z-index:2; flex-shrink:0; }
.tl-dot-sm{ width:7px; height:7px; border-radius:50%; margin-top:11px; opacity:.7; z-index:2; flex-shrink:0; }
.tl-line{ width:2px; flex-grow:1; background:var(--line-2); margin-top:4px; margin-bottom:-14px; }
.tl-content{ flex-grow:1; padding-bottom:9px; min-width:0; }
.leg-box{ background:var(--surface); border:1px solid var(--line); border-radius:14px; padding:10px 13px; }
.leg-header{ display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:5px; }
.leg-head-l{ display:flex; align-items:center; gap:8px; min-width:0; }
.mode-badge{ display:inline-flex; align-items:center; gap:4px; padding:2px 8px; border-radius:7px; font-size:.73rem; font-weight:700; white-space:nowrap; }
.leg-clock{ font-size:.78rem; font-weight:700; opacity:.85; white-space:nowrap; }
.leg-dur-pill{ font-size:.78rem; font-weight:700; padding:2px 8px; border-radius:999px; background:var(--surface-2); white-space:nowrap; }
.leg-name{ font-size:.92rem; font-weight:700; line-height:1.35; overflow-wrap:anywhere; }
.leg-meta{ font-size:.76rem; opacity:.7; margin-top:3px; }
.leg-meta a{ color:inherit; text-decoration:underline; text-underline-offset:2px; }
details.stops{ margin-top:6px; font-size:.76rem; }
details.stops summary{ cursor:pointer; opacity:.75; font-weight:600; }
details.stops ol{ margin:6px 0 0; padding-left:0; list-style:none; }
details.stops li{ display:flex; gap:10px; padding:2px 0; opacity:.85; }
details.stops li .tnum{ opacity:.75; min-width:3.1em; }
.live-bus-strip{ margin-top:8px; padding:6px 10px; border-radius:var(--r-sm); background:rgba(245,158,11,.11);
  border:1px solid rgba(245,158,11,.3); font-size:.77rem; font-weight:600; display:flex; justify-content:space-between; align-items:center; gap:6px; }
.connector-pill{ display:flex; justify-content:space-between; align-items:center; gap:8px; padding:6px 12px; border-radius:10px;
  background:rgba(128,128,128,.04); border:1px dashed var(--line-2); font-size:.78rem; }
.arrive-pill{ display:flex; justify-content:space-between; align-items:center; padding:9px 13px; border-radius:var(--r-md);
  background:rgba(34,197,94,.10); border:1px solid rgba(34,197,94,.3); font-size:.84rem; font-weight:700; }

/* Bus picker */
.bus-card{ border:1px solid var(--line-2); border-radius:13px; padding:9px 6px; text-align:center; margin-bottom:6px; background:rgba(128,128,128,.04); }
.bus-card-likely{ border:1.5px solid #F59E0B; background:linear-gradient(180deg,rgba(245,158,11,.16) 0%,rgba(245,158,11,.05) 100%); box-shadow:0 4px 14px rgba(245,158,11,.14); }
.bus-card-picked{ border:1.5px solid var(--accent); }
.bus-role{ font-size:.66rem; font-weight:700; text-transform:uppercase; letter-spacing:.03em; opacity:.85; }
.bus-eta{ font-family:'JetBrains Mono',monospace; font-variant-numeric:tabular-nums; font-size:1.25rem; font-weight:700; margin:3px 0 1px; }
.bus-wait{ font-size:.76rem; font-weight:700; }
.bus-info{ font-size:.68rem; opacity:.72; margin-top:3px; }
.foot-note{ font-size:.72rem; opacity:.55; text-align:center; margin-top:10px; }
</style>
""",
    unsafe_allow_html=True,
)

# ---------------- SESSION STATE ----------------
ss = st.session_state
qp = st.query_params
MODE_LABELS = {"now": "Now", "dep": "Leave at", "arr": "Arrive by"}
MODE_CODES = {v: k for k, v in MODE_LABELS.items()}
# Widget keys that must survive while their widget is hidden (Streamlit otherwise
# deletes a widget's state on any run where it isn't rendered).
KEEP_ALIVE = ["time_mode", "trip_time", "origin_text", "dest_text", "show_map", *DEFAULTS]


def _init(k, v):
    if k not in ss:
        ss[k] = v


_boot_now = now_sgt()
_init("time_mode", MODE_LABELS.get(qp.get("m", ""), "Now"))
_init("_mode_last", ss.time_mode)
_init("trip_time", parse_hhmm(qp.get("t")) or time(_boot_now.hour, _boot_now.minute))
_init("origin_text", qp.get("fn", ""))
_init("dest_text", qp.get("tn", ""))
_init("origin_pick", None)
_init("dest_pick", None)
_init("trip", None)
_init("selected", 0)
_init("active_legs", [])
_init("calibration", None)
_init("search_open", True)
_init("route_ver", 0)
_init("quick_ver", 0)
_init("recents", [])
_init("show_map", False)
_init("flash", None)
for _k, _v in DEFAULTS.items():
    _init(_k, _v)
for _k in KEEP_ALIVE:
    if _k in ss:
        ss[_k] = ss[_k]

if ss.time_mode == "Now":  # live mode: the clock drives the plan
    ss.trip_time = time(_boot_now.hour, _boot_now.minute)


def cfg() -> dict:
    return {k: ss[k] for k in DEFAULTS}


def mode_code() -> str:
    return MODE_CODES.get(ss.time_mode, "now")


def current_ref_dt(now=None) -> datetime:
    now = now or now_sgt()
    if mode_code() == "now":
        return now.replace(second=0, microsecond=0)
    return resolve_ref_dt(ss.trip_time, now)


def favourites() -> dict:
    try:
        raw = dict(st.secrets.get("favourites", {}))
    except Exception:
        return {}
    favs = {}
    for name, val in raw.items():
        m = COORD_RE.match(str(val))
        if m:
            favs[str(name)] = {"SEARCHVAL": str(name), "POSTAL": "★",
                               "LATITUDE": m.group(1), "LONGITUDE": m.group(2), "SOURCE": "FAV"}
    return favs


def place_label(item) -> str:
    src = item.get("SOURCE")
    name = clean_stop_name(item["SEARCHVAL"]) if src == "OneMap" else item["SEARCHVAL"]
    postal = item.get("POSTAL", "NIL")
    if src == "FAV":
        return f"★ {name}"
    return f"{name} ({postal})" if postal and postal not in ("NIL", "GPS", "OSM") else name


# ---------------- SNAPSHOT (per-trip, keyed by a random id in the URL) ----------------
def _snapshot_path(sid):
    if not sid or not SID_RE.match(sid):
        return None
    return os.path.join(SNAPSHOT_DIR, f"{sid}.json")


def save_snapshot():
    trip = ss.trip
    if not trip:
        return
    path = _snapshot_path(trip.get("sid"))
    if not path:
        return
    data = {
        "trip": trip, "selected": ss.selected, "active_legs": ss.active_legs,
        "calibration": ss.calibration, "time_mode": ss.time_mode,
        "trip_time": ss.trip_time.strftime("%H:%M"), "cfg": cfg(),
    }
    raw = json.dumps(data, sort_keys=True, default=str)
    sig = hashlib.md5(raw.encode("utf-8")).hexdigest()
    if ss.get("_snap_sig") == sig:
        return
    try:
        os.makedirs(SNAPSHOT_DIR, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps({**data, "saved_at": now_sgt().isoformat()}, default=str))
        os.replace(tmp, path)  # atomic
        ss._snap_sig = sig
    except OSError:
        pass


def load_snapshot(sid):
    """Returns 'ok', 'stale' (data loaded but should re-plan) or None."""
    path = _snapshot_path(sid)
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        age = now_sgt() - datetime.fromisoformat(data["saved_at"])
        if age > SNAPSHOT_MAX_AGE:
            return None
        ss.trip = data["trip"]
        ss.selected = int(data.get("selected", 0))
        ss.active_legs = data.get("active_legs") or copy.deepcopy(ss.trip["options"][0]["legs"])
        ss.calibration = data.get("calibration")
        ss.time_mode = data.get("time_mode", "Now")
        ss._mode_last = ss.time_mode
        if ss.time_mode != "Now":
            ss.trip_time = parse_hhmm(data.get("trip_time")) or ss.trip_time
        for k, v in (data.get("cfg") or {}).items():
            if k in DEFAULTS:
                ss[k] = v
        ss.origin_text, ss.dest_text = ss.trip["origin_name"], ss.trip["dest_name"]
        ss.route_ver += 1
        ss.search_open = False
        if ss.time_mode == "Now" and age > timedelta(minutes=20) and not ss.calibration:
            return "stale"
        return "ok"
    except Exception:
        return None


# ---------------- SEARCH ----------------
def _remember(name, ll):
    lat, lon = ll.split(",")
    item = {"SEARCHVAL": name, "POSTAL": "", "LATITUDE": lat, "LONGITUDE": lon, "SOURCE": "RECENT"}
    ss.recents = [item] + [r for r in ss.recents if r["SEARCHVAL"] != name][:5]
    return item


def run_search(start_ll, end_ll, oname, dname):
    now = now_sgt()
    mode = mode_code()
    ref = current_ref_dt(now)
    arrive_by = mode == "arr"
    note = None
    try:
        with st.spinner("Finding routes & syncing live buses…"):
            itins = fetch_onemap_routes(start_ll, end_ll, ref.strftime("%m-%d-%Y"),
                                        ref.strftime("%H:%M:00"), arrive_by)
            if not itins and arrive_by:
                itins = fetch_onemap_routes(start_ll, end_ll, ref.strftime("%m-%d-%Y"),
                                            ref.strftime("%H:%M:00"), False)
                note = "OneMap had no arrive-by results, so these are depart-at routes re-timed for your target."
    except OneMapAuthError as e:
        _onemap_token.clear()
        return False, f"OneMap login problem: {e} Please try again."
    except Exception as e:
        return False, f"Routing service error: {e}"
    if not itins:
        return False, "No public-transport routes found between these points."

    options = [o for o in (parse_itinerary(it, dname) for it in itins) if o["legs"]]
    if not options:
        return False, "Routes came back empty."
    c = cfg()

    def _key(o):
        p = plan_trip(o["legs"], c, ref, mode, now)
        return route_score(p, o["legs"], c)[0], p["total"]

    options.sort(key=_key)
    options = options[:MAX_OPTIONS]

    sid = uuid.uuid4().hex[:12]
    ss.trip = {"sid": sid, "origin_name": oname, "dest_name": dname,
               "start_ll": start_ll, "end_ll": end_ll, "options": options}
    ss.selected = 0
    ss.active_legs = copy.deepcopy(options[0]["legs"])
    ss.calibration = None
    ss.route_ver += 1
    ss.search_open = False
    ss.origin_pick = _remember(oname, start_ll)
    ss.dest_pick = _remember(dname, end_ll)

    params = {"s": start_ll, "e": end_ll, "fn": oname, "tn": dname, "m": mode, "r": "0", "sid": sid}
    if mode != "now":
        params["t"] = ss.trip_time.strftime("%H:%M")
    st.query_params.from_dict(params)
    return True, note


def find_places(side, q):
    pick = ss.get(f"{side}_pick")
    if pick and pick["SEARCHVAL"] == q:
        return [pick]
    favs = favourites()
    for name, item in favs.items():
        if name.lower() == q.lower():
            return [item]
    tok, _ = onemap_token()
    return search_places(q, tok or "")


# ---------------- CALLBACKS (run before the script, so they may edit widget keys) ----------------
def _on_mode():
    if ss.time_mode is None:  # segmented control was de-selected
        ss.time_mode = ss._mode_last
        return
    if ss._mode_last == "Now" and ss.time_mode != "Now":
        n = now_sgt()
        ss.trip_time = time(n.hour, n.minute)
    ss._mode_last = ss.time_mode


def _on_quick(side):
    key = f"{side}_quick_{ss.quick_ver}"
    item = (ss.get("_quick_map") or {}).get(ss.get(key))
    if item:
        ss[f"{side}_text"] = item["SEARCHVAL"]
        ss[f"{side}_pick"] = item
    ss.quick_ver += 1


def _on_swap():
    ss.origin_text, ss.dest_text = ss.dest_text, ss.origin_text
    ss.origin_pick, ss.dest_pick = ss.dest_pick, ss.origin_pick


def _on_edit_search():
    ss.search_open = True
    if ss.trip:
        ss.origin_text, ss.dest_text = ss.trip["origin_name"], ss.trip["dest_name"]


# ---------------- HEADER ----------------
st.markdown(
    "<div class='nav-bar'><div class='brand-wrap'><div class='brand-icon'>🚇</div><div>"
    "<div class='brand-title'>SG Transit</div>"
    "<div class='brand-sub'>OneMap routing · live LTA buses · station-depth timing</div></div></div>"
    f"<div class='live-pill tnum'><span class='pulse-dot'></span>SGT {hm(_boot_now)}</div></div>",
    unsafe_allow_html=True,
)

_tok, _auth_err = onemap_token()
if _auth_err:
    st.error(_auth_err)
    st.stop()

# ---------------- RESTORE (snapshot first, then plain URL) ----------------
if ss.trip is None and not ss.get("_restore_done"):
    ss._restore_done = True
    status = load_snapshot(qp.get("sid"))
    if status == "stale":
        t = ss.trip
        run_search(t["start_ll"], t["end_ll"], t["origin_name"], t["dest_name"])
    elif status is None and qp.get("s") and qp.get("e"):
        ok, _msg = run_search(qp["s"], qp["e"], qp.get("fn", "Origin"), qp.get("tn", "Destination"))
        if ok:
            try:
                r_idx = min(int(qp.get("r", "0")), len(ss.trip["options"]) - 1)
            except ValueError:
                r_idx = 0
            ss.selected = r_idx
            ss.active_legs = copy.deepcopy(ss.trip["options"][r_idx]["legs"])
            st.query_params["r"] = str(r_idx)

if ss.flash:
    st.info(ss.flash)
    ss.flash = None


# ---------------- SEARCH PANEL / SUMMARY BAR ----------------
def place_field(side, placeholder):
    st.text_input(side, key=f"{side}_text", placeholder=placeholder, label_visibility="collapsed")
    quick = ss._quick_map
    if quick:
        st.pills(f"{side} quick picks", list(quick.keys()), key=f"{side}_quick_{ss.quick_ver}",
                 on_change=_on_quick, args=(side,), selection_mode="single", label_visibility="collapsed")
    q = (ss.get(f"{side}_text") or "").strip()
    if not q:
        return None
    matches = find_places(side, q)
    if not matches:
        st.caption("No matches. Try a postal code or `lat,lon`.")
        return None
    if len(matches) == 1:
        st.caption(f"📍 {place_label(matches[0])}")
        return matches[0]
    return st.selectbox(f"{side} match", matches, format_func=place_label, label_visibility="collapsed")


def search_panel():
    quick = {f"★ {n}": item for n, item in favourites().items()}
    for r in ss.recents:
        lbl = clean_stop_name(r["SEARCHVAL"])
        lbl = "🕘 " + (lbl[:22] + "…" if len(lbl) > 23 else lbl)
        quick.setdefault(lbl, r)
    ss._quick_map = quick

    with st.container(border=True):
        o_choice = place_field("origin", "🟢 From: place, postal code or lat,lon")
        d_choice = place_field("dest", "🔴 To: place, postal code or lat,lon")
        st.segmented_control("When", list(MODE_LABELS.values()), key="time_mode",
                             on_change=_on_mode, selection_mode="single", label_visibility="collapsed")
        c1, c2, c3 = st.columns([2.1, 0.8, 2.3], vertical_alignment="center")
        with c1:
            if ss.time_mode == "Now":
                st.markdown(f"<div class='now-chip tnum'>● Live · {hm(now_sgt())}</div>", unsafe_allow_html=True)
            else:
                st.time_input("Time", key="trip_time", step=60, label_visibility="collapsed")
        with c2:
            st.button("⇅", help="Swap From and To", on_click=_on_swap, **stretch(st.button))
        with c3:
            go = st.button("Find routes", type="primary", disabled=not (o_choice and d_choice),
                           **stretch(st.button))

    if go and o_choice and d_choice:
        s_ll = f"{o_choice['LATITUDE']},{o_choice['LONGITUDE']}"
        e_ll = f"{d_choice['LATITUDE']},{d_choice['LONGITUDE']}"
        if s_ll == e_ll:
            st.warning("Start and destination are the same place.")
            return
        ok, msg = run_search(s_ll, e_ll, o_choice["SEARCHVAL"], d_choice["SEARCHVAL"])
        if ok:
            ss.flash = msg
            st.rerun()
        else:
            st.warning(msg)


def summary_bar():
    trip = ss.trip
    o_lbl = esc(clean_stop_name(trip["origin_name"]) or "Origin")
    d_lbl = esc(clean_stop_name(trip["dest_name"]) or "Destination")
    m = mode_code()
    when = "Leave now" if m == "now" else (f"Arrive by {ss.trip_time:%H:%M}" if m == "arr" else f"Leave {ss.trip_time:%H:%M}")
    c1, c2, c3 = st.columns([4.0, 0.8, 1.1], vertical_alignment="center")
    with c1:
        st.markdown(f"<div class='summary-bar'><span class='route-txt'>{o_lbl} → {d_lbl}</span>"
                    f"<span class='tnum muted' style='white-space:nowrap'>{esc(when)}</span></div>",
                    unsafe_allow_html=True)
    with c2:
        if st.button("⇄", help="Return trip, leaving now", **stretch(st.button)):
            ss.time_mode = ss._mode_last = "Now"
            ok, msg = run_search(trip["end_ll"], trip["start_ll"], trip["dest_name"], trip["origin_name"])
            if ok:
                ss.flash = msg
                st.rerun()
            st.warning(msg)
    with c3:
        st.button("Edit", on_click=_on_edit_search, **stretch(st.button))


# ---------------- RESULTS RENDERING ----------------
def hero_html(plan, mode, now, cal, fare, walk_m):
    segs = "".join(
        f"<div style='flex:{b['duration']};background:{b['color']}'></div>"
        for b in plan["blocks"] if b["type"] == "leg" and b["duration"] > 0
    )
    total, extra = plan["total"], plan["worst_extra"]

    def card(lbl, t, sub, main=False):
        cls = "hero-card hero-main" if main else "hero-card"
        return (f"<div class='{cls}'><div class='hero-lbl'>{esc(lbl)}</div>"
                f"<div class='hero-time'>{esc(t)}</div><div class='hero-sub'>{esc(sub)}</div></div>")

    if mode == "arr" and not cal:
        target, leave = plan["target"], plan["start"]
        until = minutes_between(now, leave)
        rel = f" · {fmt_rel_mins(until)}" if 0 < until < 360 else (" · now" if -1 <= until <= 0 else "")
        early = minutes_between(plan["arrive"], target)
        cards = (card("🛡️ Safe leave", hm(leave - timedelta(minutes=extra)), f"if you miss one (+{extra}m)")
                 + card("🎯 Leave by", hm(leave), f"{total} min{rel}", True)
                 + card("🏁 Target", hm(target), f"arrive {hm(plan['arrive'])}" + (f" · {early}m spare" if early > 0 else "")))
    else:
        start_lbl = "📍 Synced" if cal else ("🚶 Leave now" if mode == "now" else "🚶 Leave")
        until = minutes_between(now, plan["arrive"])
        rel = f" · {fmt_rel_mins(until)}" if 0 < until < 360 else ""
        cards = (card(start_lbl, hm(plan["start"]), "SGT")
                 + card("🎯 Arrive", hm(plan["arrive"]), f"{total} min{rel}", True)
                 + card("😬 If missed", hm(plan["arrive"] + timedelta(minutes=extra)), f"{total + extra} min total"))

    right = [f"<strong>Move</strong> {plan['move']}m", f"<strong>Wait</strong> {plan['wait']}m"]
    if plan["buffer"]:
        right.append(f"<strong>Buffer</strong> {plan['buffer']}m")
    left = [f"🚶 {walk_m:,} m walk"] if walk_m else []
    if fare:
        left.append(f"💳 &#36;{esc(fare)}")
    return (f"<div class='hero-grid'>{cards}</div>"
            f"<div class='split-bar-wrap'><div class='prop-bar'>{segs}</div>"
            f"<div class='split-labels'><span>{' · '.join(left)}</span><span>{' · '.join(right)}</span></div></div>")


def connector_html(b):
    return ("<div class='tl-item'><div class='tl-rail'>"
            f"<div class='tl-dot-sm' style='background:{b['color']}'></div><div class='tl-line'></div></div>"
            "<div class='tl-content'><div class='connector-pill'>"
            f"<span>{b['icon']} {esc(b['title'])}</span>"
            f"<span class='tnum muted' style='white-space:nowrap;font-weight:600'>{hm(b['start'])} · +{b['duration']}m</span>"
            "</div></div></div>")


def leg_html(b, leg):
    meta = f"Arrive {hm(b['end'])}" + (f" · {b['sub']}" if b["sub"] else "")
    link = ""
    if b["mode"] == "WALK" and leg.get("from_ll") and leg.get("to_ll"):
        tm = "bicycling" if b["display_mode"] == "BIKE" else "walking"
        url = (f"https://www.google.com/maps/dir/?api=1&origin={leg['from_ll']}"
               f"&destination={leg['to_ll']}&travelmode={tm}")
        link = f" · <a href='{esc(url)}' target='_blank' rel='noopener'>directions ↗</a>"

    strip = ""
    bus = b.get("bus")
    if bus:
        load = LOAD_LABELS.get(bus.get("load"), "")
        src = "Your pick" if bus.get("picked") else ("Live" if bus.get("live") else "Projected")
        wait = max(0, minutes_between(b["reach"], bus["eta"]))
        strip = ("<div class='live-bus-strip'>"
                 f"<span>📡 {src}: bus at <strong class='tnum'>{hm(bus['eta'])}</strong> ({wait}m wait)</span>"
                 f"<span>{esc(load)}</span></div>")

    stops_html = ""
    stops = leg.get("stops") or []
    if b["mode"] in TRANSIT and len(stops) > 2 and not b["is_cal"]:
        rows = "".join(
            f"<li><span class='tnum'>{hm(b['end'] - timedelta(minutes=s['rem_min']))}</span><span>{esc(s['name'])}</span></li>"
            for s in stops
        )
        stops_html = f"<details class='stops'><summary>{len(stops) - 1} stops · show all</summary><ol>{rows}</ol></details>"

    c = b["color"]
    return ("<div class='tl-item'><div class='tl-rail'>"
            f"<div class='tl-dot' style='background:{c};box-shadow:0 0 0 3px {c}33'></div><div class='tl-line'></div></div>"
            f"<div class='tl-content'><div class='leg-box' style='border-left:3px solid {c}'>"
            "<div class='leg-header'><div class='leg-head-l'>"
            f"<span class='mode-badge' style='background:{c}22;color:{c}'>{esc(b['badge'])}</span>"
            f"<span class='leg-clock tnum'>{hm(b['start'])} → {hm(b['end'])}</span></div>"
            f"<span class='leg-dur-pill tnum'>{b['duration']}m</span></div>"
            f"<div class='leg-name'>{esc(b['title'])}</div>"
            f"<div class='leg-meta'>{esc(meta)}{link}</div>{strip}{stops_html}</div></div></div>")


def bus_picker(b, leg):
    bus = b.get("bus")
    reach = b["reach"]
    with st.expander(f"🚌 Bus {b['route']}: choose a bus / other services (at stop {hm(reach)})"):
        if not bus or not bus.get("window"):
            err = lta_stop(b["stop_code"])[1]
            st.caption(err or "Live arrivals show up within 45 min of departure.")
            return
        if bus.get("all_before"):
            st.caption(f"All live buses arrive before {hm(reach)}, so later ones are projected from the live headway.")
        window = bus["window"]
        cols = st.columns(len(window))
        for w_i, item in enumerate(window):
            wb = item["bus"]
            diff = minutes_between(reach, wb["eta"])
            rel = f"{abs(diff)}m early" if diff < 0 else ("as you arrive" if diff == 0 else f"{diff}m wait")
            info = " · ".join(x for x in (LOAD_LABELS.get(wb.get("load"), ""),
                                          BUS_TYPES.get(wb.get("type"), ""),
                                          "♿" if wb.get("wab") else "") if x) or "—"
            is_pick = bool(bus.get("picked") and abs((wb["eta"] - bus["eta"]).total_seconds()) < 60)
            cls = "bus-card" + (" bus-card-picked" if is_pick else (" bus-card-likely" if item["is_likely"] and not bus.get("picked") else ""))
            with cols[w_i]:
                st.markdown(f"<div class='{cls}'><div class='bus-role'>{esc(item['role'])}</div>"
                            f"<div class='bus-eta'>{hm(wb['eta'])}</div><div class='bus-wait'>{esc(rel)}</div>"
                            f"<div class='bus-info'>{esc(info)}</div></div>", unsafe_allow_html=True)
                if st.button("Take this", key=f"pick_{ss.route_ver}_{b['leg_idx']}_{w_i}",
                             disabled=diff < 0, **stretch(st.button)):
                    ss.active_legs[b["leg_idx"]]["picked_eta"] = wb["eta"].isoformat()
                    st.rerun()

        a1, a2 = st.columns(2)
        with a1:
            if st.button("↺ Back to auto", key=f"auto_{ss.route_ver}_{b['leg_idx']}",
                         disabled=not leg.get("picked_eta"), **stretch(st.button)):
                ss.active_legs[b["leg_idx"]]["picked_eta"] = None
                st.rerun()
        with a2:
            if st.button("🔄 Refresh ETAs", key=f"ref_{ss.route_ver}_{b['leg_idx']}", **stretch(st.button)):
                _lta_stop.clear()
                st.rerun()

        stop_map, _ = lta_stop(b["stop_code"])
        others = []
        for svc_no, arr in (stop_map or {}).items():
            if svc_no == str(b["route"]):
                continue
            eta = next((x["eta"] for x in arr if x["eta"] >= reach - timedelta(minutes=1)), None)
            if eta:
                others.append((max(0, minutes_between(reach, eta)), eta, svc_no))
        others.sort(key=lambda x: (x[0], x[2]))
        if others:
            st.caption(f"Other services at stop {b['stop_code']}. Only switch if it runs the same way:")
            o_cols = st.columns(3)
            for o_i, (o_wait, o_eta, o_svc) in enumerate(others[:6]):
                with o_cols[o_i % 3]:
                    if st.button(f"🚌 {o_svc} · {hm(o_eta)} ({o_wait}m)",
                                 key=f"sw_{ss.route_ver}_{b['leg_idx']}_{o_svc}", **stretch(st.button)):
                        lg = ss.active_legs[b["leg_idx"]]
                        lg["route"] = o_svc
                        lg["picked_eta"] = o_eta.isoformat()
                        st.rerun()


def render_map(plan, legs, trip):
    try:
        import pydeck as pdk
    except ImportError:
        st.caption("pydeck isn't available.")
        return
    paths = []
    for b in plan["blocks"]:
        if b["type"] != "leg":
            continue
        pts = decode_polyline(legs[b["leg_idx"]].get("geom", ""))
        if len(pts) >= 2:
            paths.append({"path": pts, "color": hex_to_rgb(b["color"]), "name": b["title"]})
    if not paths:
        st.caption("No route geometry available for this trip.")
        return
    lons = [p[0] for x in paths for p in x["path"]]
    lats = [p[1] for x in paths for p in x["path"]]
    span = max(max(lons) - min(lons), max(lats) - min(lats), 0.004)
    zoom = max(10.0, min(16.0, math.log2(360 / span) - 1.4))
    ends = []
    for ll, col, name in ((trip["start_ll"], [34, 197, 94], "Start"), (trip["end_ll"], [239, 68, 68], "Destination")):
        lat, lon = map(float, ll.split(","))
        ends.append({"position": [lon, lat], "color": col, "name": name})
    deck = pdk.Deck(
        layers=[
            pdk.Layer("PathLayer", data=paths, get_path="path", get_color="color",
                      width_min_pixels=5, width_scale=1, rounded=True, pickable=True),
            pdk.Layer("ScatterplotLayer", data=ends, get_position="position", get_fill_color="color",
                      get_radius=40, radius_min_pixels=6, stroked=True, get_line_color=[255, 255, 255],
                      line_width_min_pixels=2, pickable=True),
        ],
        initial_view_state=pdk.ViewState(latitude=(min(lats) + max(lats)) / 2,
                                         longitude=(min(lons) + max(lons)) / 2, zoom=zoom),
        map_provider="carto", map_style="light",
        tooltip={"text": "{name}"},
    )
    st.pydeck_chart(deck)


def results_view():
    trip = ss.trip
    if not trip or not ss.active_legs:
        return
    now = now_sgt()
    c = cfg()
    mode = mode_code()
    ref = current_ref_dt(now)
    options = trip["options"]
    sel = min(ss.selected, len(options) - 1)
    cal = ss.calibration

    # ---- Route options (re-ranked live every refresh) ----
    ranked = []
    for idx, opt in enumerate(options):
        legs = ss.active_legs if idx == sel else opt["legs"]
        p = plan_trip(legs, c, ref, mode, now)
        score, n_tr = route_score(p, legs, c)
        ranked.append((score, p["total"], idx, p, n_tr, legs))
    ranked.sort(key=lambda x: (x[0], x[1]))

    cols = st.columns(len(ranked))
    for rank, (_, total, idx, p, n_tr, legs) in enumerate(ranked):
        chain = " ".join(f"{MODE_STYLE[lg['mode']]['icon']}{lg['route']}" for lg in legs if lg["mode"] in TRANSIT) or "🚶 Walk"
        when = f"leave {hm(p['start'])}" if mode == "arr" else f"arr {hm(p['arrive'])}"
        chg = "Direct" if n_tr == 0 else f"{n_tr} chg"
        fare = options[idx].get("fare")
        line3 = f"{chg} · S\\${fare}" if fare else chg
        label = f"#{rank + 1} · {total} min · {when}\n{chain}\n{line3}"
        with cols[rank]:
            if st.button(label, key=f"opt_{ss.route_ver}_{idx}",
                         type="primary" if idx == sel else "secondary", **stretch(st.button)):
                if idx != sel:
                    ss.selected = idx
                    ss.active_legs = copy.deepcopy(options[idx]["legs"])
                    ss.route_ver += 1
                    ss.calibration = None
                    st.query_params["r"] = str(idx)
                    st.rerun()

    legs = ss.active_legs
    rv = ss.route_ver

    # ---- MRT disruption alerts relevant to this route ----
    rail_lines = {str(lg["route"]).upper()[:2] for lg in legs if lg["mode"] in RAIL and lg.get("route")}
    if rail_lines:
        segs, msgs = fetch_train_alerts()
        for a in segs:
            if a["line"] in rail_lines:
                extra = f" Free shuttle: {a['shuttle']}." if a.get("shuttle") else ""
                st.error(f"🚨 **{a['line']} line disruption.** {a['stations']} ({a['direction']}).{extra}")
        for msg in msgs:
            if any(f"{ln}L" in msg.upper() or f"{ln} LINE" in msg.upper() for ln in rail_lines):
                st.warning(f"📢 {msg}")

    # ---- Toolbar ----
    walk_idx = [i for i, lg in enumerate(legs) if lg["mode"] == "WALK" and not is_internal_rail_walk(legs, i)]
    stop_opts = [
        {"leg_idx": i, "mode": lg["mode"], "route": lg["route"], "stop_name": s["name"], "rem_min": s["rem_min"]}
        for i, lg in enumerate(legs) if lg["mode"] in TRANSIT for s in lg.get("stops", [])[:-1]
    ]
    n_bikes = sum(1 for i in walk_idx if legs[i].get("use_bike"))
    tb1, tb2, tb3, tb4 = st.columns(4)

    with tb1:
        with st.popover("📍 Synced" if cal else "📍 On board", **stretch(st.popover)):
            if stop_opts:
                st.caption("On a bus or train already? Pick your current stop and the plan restarts from now.")
                pick = st.selectbox(
                    "Current stop", stop_opts, key=f"cal_sel_{rv}",
                    format_func=lambda x: f"{MODE_STYLE[x['mode']]['icon']} {x['route']} · {x['stop_name']} ({x['rem_min']}m left)",
                )
                b1, b2 = st.columns([2, 1])
                if b1.button("I'm here", type="primary", **stretch(st.button)):
                    ss.calibration = {**pick, "cal_dt": now_sgt().isoformat()}
                    _lta_stop.clear()
                    st.rerun()
                if b2.button("Reset", disabled=cal is None, **stretch(st.button)):
                    ss.calibration = None
                    st.rerun()
            else:
                st.caption("This route has no bus or train legs.")

    with tb2:
        with st.popover(f"🚲 Bike ({n_bikes})" if n_bikes else "🚲 Bike", **stretch(st.popover)):
            if walk_idx:
                st.caption("Swap any walk for a bike (bike-share, PMD or your own):")
                for w in walk_idx:
                    lg = legs[w]
                    w_m = max(1, round(lg["duration"] / c["walk_speed"]))
                    b_m = compute_cycle_minutes(lg.get("dist_m", 0), c["bike_speed"], c["bike_lock_min"])
                    lg["use_bike"] = st.checkbox(
                        f"To {lg['to_name']} ({lg.get('dist_m', 0)} m) · {w_m}m → {b_m}m",
                        value=bool(lg.get("use_bike")), key=f"bike_{rv}_{w}",
                    )
                st.divider()
                st.slider("Riding speed (km/h)", 8.0, 20.0, step=0.5, key="bike_speed",
                          help="Average pavement speed. Traffic-light time (~30 s per 350 m) is added for you.")
                st.number_input("Unlock + lock time (min)", 0, 6, step=1, key="bike_lock_min")
            else:
                st.caption("No walking legs on this route.")

    with tb3:
        with st.popover("⚙️ Pace", **stretch(st.popover)):
            st.slider("Walking pace (1.2× = faster)", 0.70, 1.50, step=0.05, key="walk_speed")
            st.toggle("Add MRT entry, exit & interchange time", key="use_station_buffers")
            st.number_input("Extra safety buffer (min)", 0, 30, step=1, key="extra_buffer")
            st.slider("Transfer hassle (0 = fastest only)", 0.0, 2.0, step=0.25, key="hassle_weight",
                      help="Only affects how routes are ranked. It's never added to the times shown.")

    with tb4:
        with st.popover("✏️ Tweak", **stretch(st.popover)):
            st.caption("Override any leg (minutes).")
            for i, lg in enumerate(legs):
                st.markdown(f"**{i + 1}. {MODE_STYLE[lg['mode']]['icon']} {lg['title']}**")
                e1, e2, e3 = st.columns(3)
                lg["duration"] = e1.number_input("Ride/walk", 1, 180, int(lg["duration"]), key=f"ed_d_{rv}_{i}")
                if lg["mode"] in TRANSIT:
                    lg["wait"] = e2.number_input("Wait", 0, 60, int(lg["wait"]), key=f"ed_w_{rv}_{i}",
                                                 help="Used when no live bus data applies.")
                    lg["headway"] = e3.number_input("Headway", 0, 60, int(lg["headway"]), key=f"ed_h_{rv}_{i}")
                if lg["mode"] in RAIL:
                    s1, s2 = st.columns(2)
                    lg["entry_buf"] = s1.number_input("Entry", 0, 15, int(lg.get("entry_buf", 0)), key=f"ed_en_{rv}_{i}")
                    lg["exit_buf"] = s2.number_input("Exit", 0, 15, int(lg.get("exit_buf", 0)), key=f"ed_ex_{rv}_{i}")

    # ---- Plan for the selected route (settings may have just changed) ----
    c = cfg()
    plan = plan_trip(legs, c, ref, mode, now, cal)
    opt = options[sel]

    if cal:
        note = ""
        if mode == "arr":
            d = minutes_between(plan["arrive"], ref)
            note = f" · ✅ **{d}m early** for {hm(ref)}" if d >= 0 else f" · ⚠️ **{-d}m late** for {hm(ref)}"
        st.info(f"📍 Synced on **{MODE_STYLE[cal['mode']]['icon']} {cal['route']}** at **{cal['stop_name']}** "
                f"({hm(datetime.fromisoformat(cal['cal_dt']))}){note}")
    elif mode == "arr":
        if plan.get("late"):
            st.warning(f"⚠️ This route can't get you there by {hm(ref)}. The earliest arrival is {hm(plan['arrive'])}.")
        elif plan["start"] < now - timedelta(minutes=1):
            alt = simulate(legs, now.replace(second=0, microsecond=0), c, live=True)
            d = minutes_between(ref, alt["arrive"])
            st.warning(f"⏰ The leave-by time has passed. If you leave now you'll arrive about **{hm(alt['arrive'])}** "
                       + (f"({d}m late)." if d > 0 else "(still in time)."))

    st.markdown(hero_html(plan, mode, now, cal, opt.get("fare"), opt.get("walk_m", 0)), unsafe_allow_html=True)

    sl = plan.get("slack")
    if sl and mode != "arr" and not cal and sl["mins"] >= 2:
        st.markdown(
            f"<div class='slack-pill'><span>🕒 You can leave as late as <strong class='tnum'>{hm(sl['leave_by'])}</strong> "
            f"and still catch 🚌 {esc(sl['route'])} at <span class='tnum'>{hm(sl['eta'])}</span></span>"
            f"<span class='tnum' style='white-space:nowrap'>{sl['mins']}m spare</span></div>",
            unsafe_allow_html=True,
        )

    # ---- Timeline ----
    for b in plan["blocks"]:
        if b["type"] == "connector":
            st.markdown(connector_html(b), unsafe_allow_html=True)
            continue
        leg = legs[b["leg_idx"]]
        st.markdown(leg_html(b, leg), unsafe_allow_html=True)
        if b["mode"] == "BUS" and b["stop_code"] and not b["is_cal"]:
            bus_picker(b, leg)

    st.markdown(
        "<div class='tl-item'><div class='tl-rail'><div class='tl-dot' style='background:#22C55E;box-shadow:0 0 0 3px #22C55E33'></div></div>"
        "<div class='tl-content'><div class='arrive-pill'>"
        f"<span>🏁 Arrive at {esc(clean_stop_name(trip['dest_name']) or 'Destination')}</span>"
        f"<span class='tnum'>{hm(plan['arrive'])}</span></div></div></div>",
        unsafe_allow_html=True,
    )

    # ---- Map + actions ----
    st.write("")
    if st.toggle("🗺️ Show route map", key="show_map"):
        render_map(plan, legs, trip)

    f1, f2 = st.columns(2)
    with f1:
        gmaps = (f"https://www.google.com/maps/dir/?api=1&origin={trip['start_ll']}"
                 f"&destination={trip['end_ll']}&travelmode=transit")
        st.link_button("Open in Google Maps ↗", gmaps, **stretch(st.link_button))
    with f2:
        if st.button("↻ Re-plan from now" if mode == "now" else "↻ Re-plan", key="replan", **stretch(st.button)):
            fetch_onemap_routes.clear()
            ok, msg = run_search(trip["start_ll"], trip["end_ll"], trip["origin_name"], trip["dest_name"])
            if ok:
                ss.flash = msg
                st.rerun()
            st.warning(msg)

    live_txt = f"Live · updated {now:%H:%M:%S} · refreshes every {AUTO_REFRESH_SECONDS}s" if plan["live"] else \
        "Using scheduled times. Live bus data kicks in within 45 min of departure."
    st.markdown(f"<div class='foot-note'>{esc(live_txt)}<br>Bookmark this page to reopen this trip.</div>",
                unsafe_allow_html=True)
    save_snapshot()


# ---------------- PAGE ASSEMBLY ----------------
if ss.trip and not ss.search_open:
    summary_bar()
else:
    search_panel()

if ss.trip:
    _now = now_sgt()
    _live = bool(ss.calibration) or mode_code() == "now" or abs(current_ref_dt(_now) - _now) <= timedelta(minutes=60)
    st.fragment(run_every=AUTO_REFRESH_SECONDS if _live else None)(results_view)()

save_snapshot()

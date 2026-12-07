import hashlib
import json
import os
import re
import time as pytime
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
import requests
import streamlit as st


@st.cache_resource
def get_http_session():
    s = requests.Session()
    adapter = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10)
    s.mount("https://", adapter)
    return s


SGT = ZoneInfo("Asia/Singapore")

st.set_page_config(
    page_title="SG Transit",
    page_icon="🚇",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ---------------- NETWORK-WIDE MRT STATION BUFFERS (MINUTES) ----------------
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
    "HQ", "II", "III", "IV", "V2",
}

# ---------------- DESIGN SYSTEM & CSS ----------------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}

.block-container {
    padding-top: 0.85rem;
    padding-bottom: 4rem;
    max-width: 640px;
}

#MainMenu, footer, header { visibility: hidden; }

.tnum {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
    font-variant-numeric: tabular-nums;
}

/* Unified Cobalt Primary Button (replaces default Streamlit coral) */
button[kind="primary"] {
    background: linear-gradient(135deg, #005EC4 0%, #2563EB 100%) !important;
    border: 1px solid rgba(96, 165, 250, 0.45) !important;
    color: #FFFFFF !important;
    box-shadow: 0 4px 14px rgba(37, 99, 235, 0.28) !important;
}
button[kind="primary"]:hover {
    background: linear-gradient(135deg, #0052AD 0%, #1D4ED8 100%) !important;
    border-color: rgba(147, 197, 253, 0.65) !important;
}

/* Clean multi-line wrapping for Route Option buttons */
div[data-testid="stButton"] button {
    border-radius: 11px !important;
    transition: all 0.15s ease;
}
div[data-testid="stButton"] button p {
    white-space: pre-wrap !important;
    line-height: 1.3 !important;
    font-size: 0.82rem !important;
    font-weight: 600 !important;
}

/* Header Bar */
.nav-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 2px 2px 10px 2px;
}
.brand-wrap { display: flex; align-items: center; gap: 10px; }
.brand-icon {
    width: 34px; height: 34px; border-radius: 10px;
    background: linear-gradient(135deg, #005EC4 0%, #3498DB 100%);
    display: flex; align-items: center; justify-content: center;
    font-size: 1.1rem; box-shadow: 0 4px 12px rgba(0, 94, 196, 0.28);
}
.brand-title { font-size: 1.2rem; font-weight: 800; letter-spacing: -0.025em; line-height: 1.1; }
.brand-sub { font-size: 0.72rem; opacity: 0.6; font-weight: 500; }
.live-pill {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 4px 10px; border-radius: 999px;
    background: rgba(46, 204, 113, 0.12); border: 1px solid rgba(46, 204, 113, 0.28);
    color: #2ECC71; font-size: 0.72rem; font-weight: 700;
}
.pulse-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: #2ECC71; box-shadow: 0 0 0 3px rgba(46, 204, 113, 0.25);
}

/* Collapsed Summary Bar */
.summary-bar {
    background: rgba(128, 128, 128, 0.07);
    border: 1px solid rgba(128, 128, 128, 0.16);
    border-radius: 11px; padding: 8px 12px;
    font-size: 0.84rem; font-weight: 600;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
}

.mode-badge {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 2px 8px; border-radius: 7px;
    font-size: 0.73rem; font-weight: 700; letter-spacing: 0.01em; white-space: nowrap;
}

/* Hero Dashboard */
.hero-grid {
    display: grid; grid-template-columns: 1fr 1.28fr 1fr;
    gap: 10px; margin: 6px 0 10px 0;
}
.hero-card {
    background: rgba(128, 128, 128, 0.06);
    border: 1px solid rgba(128, 128, 128, 0.15);
    border-radius: 16px; padding: 11px 10px; text-align: center;
}
.hero-card-main {
    background: linear-gradient(180deg, rgba(37, 99, 235, 0.16) 0%, rgba(37, 99, 235, 0.05) 100%);
    border: 1.5px solid rgba(59, 130, 246, 0.55);
    box-shadow: 0 6px 22px rgba(37, 99, 235, 0.14);
}
.hero-lbl {
    font-size: 0.67rem; text-transform: uppercase;
    letter-spacing: 0.06em; opacity: 0.68; font-weight: 700;
}
.hero-time {
    font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums;
    font-size: 1.44rem; font-weight: 700; letter-spacing: -0.03em; margin: 3px 0 1px 0;
}
.hero-card-main .hero-time { font-size: 1.64rem; }
.hero-sub { font-size: 0.72rem; opacity: 0.78; font-weight: 600; }

.split-bar-wrap {
    background: rgba(128, 128, 128, 0.05);
    border: 1px solid rgba(128, 128, 128, 0.12);
    border-radius: 12px; padding: 9px 12px; margin-bottom: 14px;
}
.prop-bar {
    display: flex; height: 6px; border-radius: 999px;
    overflow: hidden; gap: 2px; margin-bottom: 8px;
    background: rgba(128, 128, 128, 0.12);
}
.split-labels {
    display: flex; justify-content: space-between;
    font-size: 0.75rem; opacity: 0.82; flex-wrap: wrap; gap: 6px;
}

/* Vertical Timeline Rail */
.tl-item { display: flex; gap: 12px; position: relative; }
.tl-rail { display: flex; flex-direction: column; align-items: center; width: 18px; flex-shrink: 0; }
.tl-dot { width: 11px; height: 11px; border-radius: 50%; margin-top: 14px; z-index: 2; flex-shrink: 0; }
.tl-dot-sm { width: 7px; height: 7px; border-radius: 50%; margin-top: 10px; opacity: 0.65; z-index: 2; flex-shrink: 0; }
.tl-line { width: 2px; flex-grow: 1; background: rgba(128, 128, 128, 0.22); margin-top: 4px; margin-bottom: -14px; }
.tl-content { flex-grow: 1; padding-bottom: 10px; }
.leg-box {
    background: rgba(128, 128, 128, 0.06);
    border: 1px solid rgba(128, 128, 128, 0.15);
    border-radius: 14px; padding: 11px 14px;
}
.leg-header { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 5px; }
.leg-clock {
    font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums;
    font-size: 0.78rem; font-weight: 700; opacity: 0.85;
}
.leg-dur-pill {
    font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; font-weight: 700;
    padding: 2px 8px; border-radius: 999px; background: rgba(128, 128, 128, 0.14);
}
.leg-name { font-size: 0.92rem; font-weight: 700; line-height: 1.35; }
.leg-meta { font-size: 0.76rem; opacity: 0.68; margin-top: 3px; }

.live-bus-strip {
    margin-top: 8px; padding: 6px 10px; border-radius: 9px;
    background: rgba(243, 156, 18, 0.11); border: 1px solid rgba(243, 156, 18, 0.30);
    font-size: 0.77rem; font-weight: 600;
    display: flex; justify-content: space-between; align-items: center; gap: 6px;
}

.connector-pill {
    display: flex; justify-content: space-between; align-items: center;
    padding: 6px 12px; border-radius: 10px;
    background: rgba(128, 128, 128, 0.04); border: 1px dashed rgba(128, 128, 128, 0.22);
    font-size: 0.79rem;
}

.arrive-pill {
    display: flex; justify-content: space-between; align-items: center;
    padding: 8px 13px; border-radius: 12px;
    background: rgba(46, 204, 113, 0.10); border: 1px solid rgba(46, 204, 113, 0.28);
    font-size: 0.83rem; font-weight: 700;
}

.bus-card {
    border: 1px solid rgba(128, 128, 128, 0.22); border-radius: 13px;
    padding: 10px 8px; text-align: center; margin-bottom: 6px;
    background: rgba(128, 128, 128, 0.04);
}
.bus-card-likely {
    border: 1.5px solid #F39C12;
    background: linear-gradient(180deg, rgba(243, 156, 18, 0.15) 0%, rgba(243, 156, 18, 0.05) 100%);
    box-shadow: 0 4px 14px rgba(243, 156, 18, 0.14);
}
.bus-role { font-size: 0.70rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.03em; opacity: 0.85; }
.bus-eta { font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; font-size: 1.32rem; font-weight: 700; margin: 4px 0 2px 0; }
.bus-wait { font-size: 0.78rem; font-weight: 700; }
.bus-info { font-size: 0.70rem; opacity: 0.72; margin-top: 4px; }
</style>
""",
    unsafe_allow_html=True,
)

MODE_STYLE = {
    "WALK": {"icon": "🚶", "color": "#2ECC71", "name": "Walk"},
    "BIKE": {"icon": "🚲", "color": "#1ABC9C", "name": "Cycle"},
    "BUS": {"icon": "🚌", "color": "#F39C12", "name": "Bus"},
    "SUBWAY": {"icon": "🚇", "color": "#3498DB", "name": "MRT"},
    "TRAM": {"icon": "🚊", "color": "#9B59B6", "name": "LRT"},
}

MRT_LINE_COLORS = {
    "NS": "#D42E12", "EW": "#009645", "CG": "#009645", "NE": "#9900AA",
    "CC": "#FA9E0D", "CE": "#FA9E0D", "DT": "#005EC4", "TE": "#9D5B25",
    "BP": "#748477", "SK": "#748477", "PG": "#748477",
}

LOAD_LABELS = {"SEA": "🟢 Seats", "SDA": "🟡 Standing", "LSD": "🔴 Crowded"}


def clean_stop_name(raw_name):
    if not raw_name:
        return ""
    s = raw_name.strip()
    if s.upper() in ["ORIGIN", "DESTINATION"]:
        return s.title()
    s_upper = s.upper()
    if s_upper.endswith(" MRT STATION"):
        s = s[: -len(" MRT STATION")].title() + " MRT"
    elif s_upper.endswith(" LRT STATION"):
        s = s[: -len(" LRT STATION")].title() + " LRT"
    else:
        tokens = []
        for tok in s.split():
            bare = re.sub(r"[^A-Za-z0-9]", "", tok).upper()
            if bare in PRESERVE_UPPER:
                tokens.append(tok.upper())
            else:
                tokens.append(tok.title())
        s = " ".join(tokens)
    return s


def fmt_rel_mins(mins):
    if mins <= 0:
        return "now"
    if mins < 60:
        return f"in {mins}m"
    h, m = divmod(mins, 60)
    return f"in {h}h {m}m" if m else f"in {h}h"


def lookup_station_buffer(cleaned_name, mode):
    key = cleaned_name.lower().strip()
    if key in STATION_BUFFERS:
        return STATION_BUFFERS[key]
    return 1 if mode == "TRAM" or key.endswith(" lrt") else 2

def is_internal_rail_walk(legs, walk_idx):
    """True when OneMap emits a short paid-area WALK leg inside the same MRT/LRT interchange."""
    if walk_idx <= 0 or walk_idx >= len(legs) - 1:
        return False
    prev_lg = legs[walk_idx - 1]
    curr_lg = legs[walk_idx]
    next_lg = legs[walk_idx + 1]
    if curr_lg["mode"] != "WALK":
        return False
    if prev_lg["mode"] not in ["SUBWAY", "TRAM"] or next_lg["mode"] not in ["SUBWAY", "TRAM"]:
        return False
    same_stn = prev_lg["to_name"].lower().strip() == next_lg["from_name"].lower().strip()
    return same_stn or curr_lg.get("dist_m", 0) <= 180

def get_line_color(route_code, default_color):
    prefix = "".join(ch for ch in str(route_code).upper() if ch.isalpha())[:2]
    return MRT_LINE_COLORS.get(prefix, default_color)


def compute_cycle_minutes(dist_m, bike_speed_kmh, bike_lock_min):
    if dist_m <= 0:
        return 1
    ride_min = (dist_m / 1000.0) / max(5.0, bike_speed_kmh) * 60.0
    light_min = (dist_m / 350.0) * 0.5
    return max(1, round(ride_min + light_min + bike_lock_min))


def get_walk_or_bike_minutes(leg, walk_speed, bike_speed_kmh, bike_lock_min):
    if leg["mode"] != "WALK":
        return leg["duration"]
    if leg.get("use_bike"):
        return compute_cycle_minutes(leg.get("dist_m", 0), bike_speed_kmh, bike_lock_min)
    return max(1, round(leg["duration"] / walk_speed))


# ---------------- ONEMAP & LTA API HELPERS ----------------
@st.cache_data(ttl=72000, show_spinner=False)
def get_onemap_token():
    email = st.secrets.get("ONEMAP_EMAIL", "")
    password = st.secrets.get("ONEMAP_PASSWORD", "")
    if not email or not password:
        return None, "Missing ONEMAP_EMAIL or ONEMAP_PASSWORD in Streamlit Secrets."
    try:
        resp = get_http_session().post(
            "https://www.onemap.gov.sg/api/auth/post/getToken",
            json={"email": email, "password": password},
            timeout=10,
        )
        resp.raise_for_status()
        token = resp.json().get("access_token")
        return (token, None) if token else (None, "OneMap auth failed.")
    except Exception as e:
        return None, f"OneMap authentication error: {e}"


@st.cache_data(ttl=300, show_spinner=False)
def fetch_lta_train_alerts():
    """Fetches live MRT/LRT service disruption alerts using existing LTA_ACCOUNT_KEY."""
    lta_key = st.secrets.get("LTA_ACCOUNT_KEY", "")
    if not lta_key:
        return []
    try:
        resp = get_http_session().get(
            "https://datamall2.mytransport.sg/ltaodataservice/TrainServiceAlerts",
            headers={"AccountKey": lta_key, "accept": "application/json"},
            timeout=5,
        )
        if resp.status_code != 200:
            return []
        val = resp.json().get("value", {})
        if val.get("Status") == 2:  # 1 = Normal, 2 = Disrupted
            alerts = []
            for seg in val.get("AffectedSegments", []):
                line = str(seg.get("Line", "")).upper()[:2]
                alerts.append(
                    {
                        "line": line,
                        "direction": seg.get("Direction", ""),
                        "stations": seg.get("Stations", ""),
                    }
                )
            return alerts
        return []
    except Exception:
        return []


@st.cache_data(ttl=300, show_spinner=False)
def search_places(query, token):
    q = query.strip()
    if not q:
        return []

    coord_match = re.match(r"^\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*$", q)
    if coord_match:
        lat, lon = coord_match.group(1), coord_match.group(2)
        return [
            {
                "SEARCHVAL": f"Pinned Location ({lat}, {lon})",
                "POSTAL": "GPS",
                "LATITUDE": lat,
                "LONGITUDE": lon,
                "SOURCE": "GPS",
            }
        ]

    results = []
    seen = set()

    def _add(item):
        key = (
            item["SEARCHVAL"].lower().strip(),
            round(float(item["LATITUDE"]), 3),
            round(float(item["LONGITUDE"]), 3),
        )
        if key not in seen:
            seen.add(key)
            results.append(item)

    try:
        resp = get_http_session().get(
            "https://www.onemap.gov.sg/api/common/elastic/search",
            headers={"Authorization": token},
            params={"searchVal": q, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1},
            timeout=8,
        )
        resp.raise_for_status()
        for r in resp.json().get("results", [])[:5]:
            _add(
                {
                    "SEARCHVAL": r.get("SEARCHVAL", ""),
                    "POSTAL": r.get("POSTAL", "NIL"),
                    "LATITUDE": r.get("LATITUDE", ""),
                    "LONGITUDE": r.get("LONGITUDE", ""),
                    "SOURCE": "OneMap",
                }
            )
    except Exception:
        pass

    if len(results) < 4:
        try:
            resp = get_http_session().get(
                "https://photon.komoot.io/api/",
                params={
                    "q": q,
                    "lat": 1.3521,
                    "lon": 103.8198,
                    "bbox": "103.6,1.15,104.1,1.48",
                    "limit": 6,
                },
                headers={"User-Agent": "SGTransitEstimator/1.0"},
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
                postcode = props.get("postcode") or "OSM"
                _add(
                    {
                        "SEARCHVAL": label,
                        "POSTAL": postcode,
                        "LATITUDE": str(lat),
                        "LONGITUDE": str(lon),
                        "SOURCE": "OSM",
                    }
                )
        except Exception:
            pass

    if not results:
        try:
            resp = get_http_session().get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": q, "format": "json", "countrycodes": "sg", "limit": 5},
                headers={"User-Agent": "SGTransitEstimator/1.0"},
                timeout=6,
            )
            resp.raise_for_status()
            for item in resp.json():
                parts = [p.strip() for p in item.get("display_name", "").split(",")[:2]]
                _add(
                    {
                        "SEARCHVAL": " · ".join(parts),
                        "POSTAL": "OSM",
                        "LATITUDE": str(item["lat"]),
                        "LONGITUDE": str(item["lon"]),
                        "SOURCE": "OSM",
                    }
                )
        except Exception:
            pass

    return results[:8]


@st.cache_data(ttl=120, show_spinner=False)
def fetch_onemap_routes(start_latlon, end_latlon, ref_dt_iso, token, max_walk=2500, arrive_by=False):
    ref_dt = datetime.fromisoformat(ref_dt_iso) if isinstance(ref_dt_iso, str) else ref_dt_iso
    session = get_http_session()

    def _query(pt_mode, count):
        params = {
            "start": start_latlon,
            "end": end_latlon,
            "routeType": "pt",
            "date": ref_dt.strftime("%m-%d-%Y"),
            "time": ref_dt.strftime("%H:%M:%S"),
            "mode": pt_mode,
            "maxWalkDistance": str(max_walk),
            "numItineraries": count,
        }
        if arrive_by:
            params["arriveBy"] = "true"
        try:
            r = session.get(
                "https://www.onemap.gov.sg/api/public/routingsvc/route",
                headers={"Authorization": token},
                params=params,
                timeout=12,
            )
            return r.json().get("plan", {}).get("itineraries", []) if r.status_code == 200 else []
        except Exception:
            return []

    combined, seen_sigs = [], set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_transit = pool.submit(_query, "TRANSIT", "3")
        f_rail = pool.submit(_query, "RAIL", "3")
        for itins in (f_transit.result(), f_rail.result()):
            for itin in itins:
                sig = tuple(
                    (lg.get("mode"), lg.get("routeShortName") or lg.get("route") or "")
                    for lg in itin.get("legs", [])
                    if lg.get("mode", "").upper() != "WALK"
                )
                if sig not in seen_sigs:
                    seen_sigs.add(sig)
                    combined.append(itin)
    return combined


@st.cache_data(ttl=30, show_spinner=False)
def fetch_lta_stop_data(stop_code):
    """Single LTA call per stop returning all services with full load & type details."""
    lta_key = st.secrets.get("LTA_ACCOUNT_KEY", "")
    if not lta_key or not stop_code:
        return None, "Missing LTA_ACCOUNT_KEY in Streamlit Secrets."
    try:
        resp = get_http_session().get(
            "https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival",
            headers={"AccountKey": lta_key, "accept": "application/json"},
            params={"BusStopCode": str(stop_code).strip()},
            timeout=6,
        )
        resp.raise_for_status()
        stop_map = {}
        for svc in resp.json().get("Services", []):
            svc_no = str(svc.get("ServiceNo", "")).strip()
            arrivals = []
            for slot in ["NextBus", "NextBus2", "NextBus3"]:
                bus = svc.get(slot, {})
                eta_str = bus.get("EstimatedArrival", "")
                if eta_str:
                    arrivals.append(
                        {
                            "eta_dt": datetime.fromisoformat(eta_str).astimezone(SGT),
                            "load": bus.get("Load", ""),
                            "type": bus.get("Type", ""),
                        }
                    )
            if svc_no and arrivals:
                arrivals.sort(key=lambda x: x["eta_dt"])
                stop_map[svc_no] = arrivals
        return stop_map, None
    except Exception as e:
        return None, f"LTA API error: {e}"


def fetch_lta_bus_arrivals(stop_code, service_no):
    stop_map, err = fetch_lta_stop_data(stop_code)
    if err or stop_map is None:
        return None, err
    return stop_map.get(str(service_no).strip(), []), None


def select_chronological_bus_window(arrivals, reach_stop_dt):
    if not arrivals:
        return [], False

    if len(arrivals) >= 2:
        headway = arrivals[-1]["eta_dt"] - arrivals[-2]["eta_dt"]
        if headway.total_seconds() < 120:
            headway = timedelta(minutes=15)
    else:
        headway = timedelta(minutes=15)

    extended = [{"eta_dt": b["eta_dt"], "load": b["load"], "type": b["type"], "est": False} for b in arrivals]
    all_live_before = all(b["eta_dt"] < reach_stop_dt for b in extended)

    while extended[-1]["eta_dt"] < reach_stop_dt and len(extended) < 12:
        extended.append({"eta_dt": extended[-1]["eta_dt"] + headway, "load": "", "type": "Est.", "est": True})

    likely_idx = next(i for i, b in enumerate(extended) if b["eta_dt"] >= reach_stop_dt)
    if likely_idx + 1 >= len(extended):
        extended.append({"eta_dt": extended[-1]["eta_dt"] + headway, "load": "", "type": "Est.", "est": True})

    window = []
    if likely_idx > 0:
        b = extended[likely_idx - 1]
        window.append({"role": "⏪ Earlier" + (" (Est)" if b["est"] else ""), "is_likely": False, "bus": b})

    b_likely = extended[likely_idx]
    window.append({"role": "🎯 Most Likely" + (" (Est)" if b_likely["est"] else ""), "is_likely": True, "bus": b_likely})

    b_next = extended[likely_idx + 1]
    window.append({"role": "⏩ Next" + (" (Est)" if b_next["est"] else ""), "is_likely": False, "bus": b_next})

    if likely_idx == 0 and len(extended) >= 3:
        b_fol = extended[2]
        window.append({"role": "⏭️ Following" + (" (Est)" if b_fol["est"] else ""), "is_likely": False, "bus": b_fol})

    return window, all_live_before


def parse_itinerary_to_legs(itin, dest_label=""):
    legs = []
    raw_legs = itin.get("legs", [])
    clean_dest = clean_stop_name(dest_label) if dest_label else "Destination"

    for i, lg in enumerate(raw_legs):
        mode = lg.get("mode", "WALK").upper()
        if mode not in MODE_STYLE:
            mode = "SUBWAY" if "RAIL" in mode else "WALK"

        dur_min = max(1, round(lg.get("duration", 60) / 60))
        dist_m = round(lg.get("distance", 0))
        from_obj = lg.get("from", {})
        to_obj = lg.get("to", {})
        from_name = clean_stop_name(from_obj.get("name", "Origin"))
        to_name = clean_stop_name(to_obj.get("name", "Destination"))
        if to_name == "Destination" and clean_dest:
            to_name = clean_dest

        # Skip redundant stub walk (<=120m) to/from the exact same MRT/LRT station
        if mode == "WALK" and dist_m <= 120:
            if i == len(raw_legs) - 1 and legs and legs[-1]["mode"] in ["SUBWAY", "TRAM"]:
                if legs[-1]["to_name"].lower().strip() == to_name.lower().strip():
                    continue
            if i == 0 and len(raw_legs) > 1 and raw_legs[1].get("mode", "").upper() in ["SUBWAY", "TRAM"]:
                next_from = clean_stop_name(raw_legs[1].get("from", {}).get("name", ""))
                if next_from.lower().strip() == from_name.lower().strip():
                    continue

        stop_code = from_obj.get("stopCode", "")
        to_stop_code = to_obj.get("stopCode", "")
        route_short = lg.get("routeShortName") or lg.get("route") or ""
        inter_stops = lg.get("intermediateStops", [])
        num_stops = len(inter_stops) + 1 if mode in ["BUS", "SUBWAY", "TRAM"] else 0

        stops = []
        entry_buf = 0
        exit_buf = 0
        if mode in ["BUS", "SUBWAY", "TRAM"]:
            leg_start_ms = lg.get("startTime", 0)
            leg_end_ms = lg.get("endTime", 0)
            all_nodes = [{"name": from_name, "code": stop_code, "ts": leg_start_ms}]
            for s in inter_stops:
                all_nodes.append(
                    {
                        "name": clean_stop_name(s.get("name", "Stop")),
                        "code": s.get("stopCode", ""),
                        "ts": s.get("arrival") or s.get("departure") or 0,
                    }
                )
            all_nodes.append({"name": to_name, "code": to_stop_code, "ts": leg_end_ms})

            total_hops = max(1, len(all_nodes) - 1)
            for idx_n, node in enumerate(all_nodes):
                if leg_end_ms > node["ts"] > 0:
                    rem_m = max(0, round((leg_end_ms - node["ts"]) / 60000))
                else:
                    rem_m = max(0, round(dur_min * ((total_hops - idx_n) / total_hops)))
                display_label = f"{node['name']} ({node['code']})" if mode == "BUS" and node["code"] else node["name"]
                stops.append({"name": display_label, "rem_min": rem_m})

        if mode in ["SUBWAY", "TRAM"]:
            entry_buf = lookup_station_buffer(from_name, mode)
            exit_buf = lookup_station_buffer(to_name, mode)

        wait_min = 0
        if legs and mode in ["BUS", "SUBWAY", "TRAM"]:
            prev_end_ms = raw_legs[i - 1].get("endTime", 0)
            curr_start_ms = lg.get("startTime", 0)
            if curr_start_ms > prev_end_ms > 0:
                wait_min = max(0, round((curr_start_ms - prev_end_ms) / 60000))

        if mode == "WALK":
            title = f"Walk to {to_name}"
            subtitle = f"{dist_m}m"
        elif mode == "BUS":
            f_txt = f"{from_name} ({stop_code})" if stop_code else from_name
            t_txt = f"{to_name} ({to_stop_code})" if to_stop_code else to_name
            title = f"{f_txt} → {t_txt}"
            subtitle = f"{num_stops} stops"
        else:
            title = f"{from_name} → {to_name}"
            subtitle = f"{num_stops} stops"

        legs.append(
            {
                "mode": mode,
                "title": title,
                "subtitle": subtitle,
                "route": route_short,
                "from_name": from_name,
                "to_name": to_name,
                "stop_code": stop_code,
                "dist_m": dist_m,
                "use_bike": False,
                "num_stops": num_stops,
                "stops": stops,
                "duration": dur_min,
                "wait": wait_min,
                "headway": 10 if mode == "BUS" else (5 if mode in ["SUBWAY", "TRAM"] else 0),
                "entry_buf": entry_buf,
                "exit_buf": exit_buf,
                "live_injected": False,
            }
        )
    return legs

def compute_legs_total_mins(legs, walk_speed, use_station_buffers, extra_buffer, bike_speed=12.5, bike_lock=2):
    total = 0
    for i, leg in enumerate(legs):
        prev_leg = legs[i - 1] if i > 0 else None
        next_leg = legs[i + 1] if i + 1 < len(legs) else None

        if use_station_buffers and leg["mode"] in ["SUBWAY", "TRAM"]:
            is_interchange = prev_leg is not None and prev_leg["mode"] in ["SUBWAY", "TRAM"]
            from_internal_walk = i >= 2 and is_internal_rail_walk(legs, i - 1)
            if is_interchange:
                total += STATION_INTERCHANGE_BUFFERS.get(leg["from_name"].lower(), 3)
            elif not from_internal_walk:
                total += leg.get("entry_buf", 0)

        move_m = get_walk_or_bike_minutes(leg, walk_speed, bike_speed, bike_lock)
        total += leg.get("wait", 0) + move_m

        if use_station_buffers and leg["mode"] in ["SUBWAY", "TRAM"]:
            next_is_mrt = next_leg is not None and next_leg["mode"] in ["SUBWAY", "TRAM"]
            to_internal_walk = i + 2 < len(legs) and is_internal_rail_walk(legs, i + 1)
            if not next_is_mrt and not to_internal_walk:
                total += leg.get("exit_buf", 0)

    return total + extra_buffer


def inject_live_bus_wait(legs, ref_dt, walk_speed, use_station_buffers, extra_buffer=0, arrive_by=False, bike_speed=12.5, bike_lock=2):
    if isinstance(ref_dt, str):
        ref_dt = datetime.fromisoformat(ref_dt)

    now_sgt = datetime.now(SGT)
    if arrive_by:
        est_total = compute_legs_total_mins(legs, walk_speed, use_station_buffers, extra_buffer, bike_speed, bike_lock)
        est_depart_dt = ref_dt - timedelta(minutes=est_total)
    else:
        est_depart_dt = ref_dt

    if abs((est_depart_dt - now_sgt).total_seconds()) > 2700:
        return legs

    cursor = est_depart_dt
    for i, leg in enumerate(legs):
        prev_leg = legs[i - 1] if i > 0 else None
        next_leg = legs[i + 1] if i + 1 < len(legs) else None

        if use_station_buffers and leg["mode"] in ["SUBWAY", "TRAM"]:
            is_ic = prev_leg is not None and prev_leg["mode"] in ["SUBWAY", "TRAM"]
            from_internal_walk = i >= 2 and is_internal_rail_walk(legs, i - 1)
            if is_ic:
                cursor += timedelta(minutes=STATION_INTERCHANGE_BUFFERS.get(leg["from_name"].lower(), 3))
            elif not from_internal_walk:
                cursor += timedelta(minutes=leg.get("entry_buf", 0))

        if leg["mode"] == "BUS" and leg["stop_code"]:
            arrivals, err = fetch_lta_bus_arrivals(leg["stop_code"], leg["route"])
            if arrivals and not err:
                window, _ = select_chronological_bus_window(arrivals, cursor)
                likely = next((w["bus"] for w in window if w["is_likely"]), None)
                if likely:
                    diff_m = max(0, round((likely["eta_dt"] - cursor).total_seconds() / 60))
                    leg["wait"] = diff_m
                    leg["live_injected"] = True
            break

        move_m = get_walk_or_bike_minutes(leg, walk_speed, bike_speed, bike_lock)
        cursor += timedelta(minutes=leg.get("wait", 0) + move_m)

        if use_station_buffers and leg["mode"] in ["SUBWAY", "TRAM"]:
            next_is_mrt = next_leg is not None and next_leg["mode"] in ["SUBWAY", "TRAM"]
            to_internal_walk = i + 2 < len(legs) and is_internal_rail_walk(legs, i + 1)
            if not next_is_mrt and not to_internal_walk:
                cursor += timedelta(minutes=leg.get("exit_buf", 0))

    return legs

def compute_weighted_transfers(legs):
    transit_legs = [lg for lg in legs if lg["mode"] in ["BUS", "SUBWAY", "TRAM"]]
    if len(transit_legs) <= 1:
        return 0.0, 0
    c_eff = 0.0
    for next_lg in transit_legs[1:]:
        c_eff += 1.25 if next_lg["mode"] == "BUS" else 1.0
    return c_eff, len(transit_legs) - 1


def compute_route_score(legs, walk_speed, use_station_buffers, extra_buffer, hassle_weight=1.0, bike_speed=12.5, bike_lock=2):
    total_mins = compute_legs_total_mins(legs, walk_speed, use_station_buffers, extra_buffer, bike_speed, bike_lock)
    c_eff, raw_transfers = compute_weighted_transfers(legs)
    penalty = hassle_weight * (1.5 * c_eff * c_eff + 1.5 * c_eff)
    return total_mins + penalty, total_mins, raw_transfers


# ---------------- PERSISTENT SNAPSHOT (DIRTY-CHECKED) ----------------
STATE_FILE = "/tmp/sg_transit_state.json"


def save_trip_snapshot():
    if not st.session_state.get("itineraries"):
        return
    cal = st.session_state.get("calibration")
    cal_ser = {**cal, "cal_dt": cal["cal_dt"].isoformat()} if cal else None
    core_state = {
        "time_mode": st.session_state.time_mode,
        "depart_time": st.session_state.depart_time.strftime("%H:%M"),
        "active_origin_name": st.session_state.active_origin_name,
        "active_dest_name": st.session_state.active_dest_name,
        "active_start_ll": st.session_state.get("active_start_ll", ""),
        "active_end_ll": st.session_state.get("active_end_ll", ""),
        "itineraries": st.session_state.itineraries,
        "parsed_options": st.session_state.parsed_options,
        "selected_itin_idx": st.session_state.selected_itin_idx,
        "active_legs": st.session_state.active_legs,
        "calibration": cal_ser,
        "walk_speed": st.session_state.walk_speed,
        "bike_speed": st.session_state.bike_speed,
        "bike_lock_min": st.session_state.bike_lock_min,
        "use_station_buffers": st.session_state.use_station_buffers,
        "extra_buffer": st.session_state.extra_buffer,
        "hassle_weight": st.session_state.hassle_weight,
    }
    raw = json.dumps(core_state, sort_keys=True)
    sig = hashlib.md5(raw.encode("utf-8")).hexdigest()
    if st.session_state.get("_last_saved_sig") == sig:
        return

    core_state["saved_at"] = datetime.now(SGT).isoformat()
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(core_state, f)
        st.session_state["_last_saved_sig"] = sig
    except Exception:
        pass


def load_trip_snapshot(max_age_hours=6):
    if not os.path.exists(STATE_FILE):
        return False
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        saved_at = datetime.fromisoformat(data["saved_at"])
        if (datetime.now(SGT) - saved_at) > timedelta(hours=max_age_hours):
            return False

        st.session_state.time_mode = data.get("time_mode", "Leave At")
        hh, mm = map(int, data["depart_time"].split(":"))
        st.session_state.depart_time = time(hh, mm)
        st.session_state.active_origin_name = data.get("active_origin_name", "")
        st.session_state.active_dest_name = data.get("active_dest_name", "")
        st.session_state.active_start_ll = data.get("active_start_ll", "")
        st.session_state.active_end_ll = data.get("active_end_ll", "")
        st.session_state.origin_text = st.session_state.active_origin_name
        st.session_state.dest_text = st.session_state.active_dest_name
        st.session_state.itineraries = data.get("itineraries", [])
        st.session_state.parsed_options = data.get("parsed_options", [])
        st.session_state.selected_itin_idx = data.get("selected_itin_idx", 0)
        st.session_state.active_legs = data.get("active_legs", [])

        cal = data.get("calibration")
        if cal and cal.get("cal_dt"):
            cal["cal_dt"] = datetime.fromisoformat(cal["cal_dt"])
            st.session_state.calibration = cal

        for k in ["walk_speed", "bike_speed", "bike_lock_min", "use_station_buffers", "extra_buffer", "hassle_weight"]:
            if k in data:
                st.session_state[k] = data[k]

        st.session_state.route_ver += 1
        st.session_state.search_expanded = False
        return True
    except Exception:
        return False


# ---------------- SESSION STATE ----------------
qp = st.query_params
if "time_mode" not in st.session_state:
    st.session_state.time_mode = "Arrive By" if qp.get("m") == "arr" else "Leave At"
if "depart_time" not in st.session_state:
    now_sgt = datetime.now(SGT)
    st.session_state.depart_time = time(now_sgt.hour, now_sgt.minute)
if "origin_text" not in st.session_state:
    st.session_state.origin_text = qp.get("fn", "")
if "dest_text" not in st.session_state:
    st.session_state.dest_text = qp.get("tn", "")
if "active_origin_name" not in st.session_state:
    st.session_state.active_origin_name = qp.get("fn", "")
if "active_dest_name" not in st.session_state:
    st.session_state.active_dest_name = qp.get("tn", "")
if "active_start_ll" not in st.session_state:
    st.session_state.active_start_ll = qp.get("s", "")
if "active_end_ll" not in st.session_state:
    st.session_state.active_end_ll = qp.get("e", "")
if "itineraries" not in st.session_state:
    st.session_state.itineraries = []
if "parsed_options" not in st.session_state:
    st.session_state.parsed_options = []
if "selected_itin_idx" not in st.session_state:
    st.session_state.selected_itin_idx = 0
if "active_legs" not in st.session_state:
    st.session_state.active_legs = []
if "calibration" not in st.session_state:
    st.session_state.calibration = None
if "search_expanded" not in st.session_state:
    st.session_state.search_expanded = True
if "walk_speed" not in st.session_state:
    st.session_state.walk_speed = 1.10
if "bike_speed" not in st.session_state:
    st.session_state.bike_speed = 12.5
if "bike_lock_min" not in st.session_state:
    st.session_state.bike_lock_min = 2
if "use_station_buffers" not in st.session_state:
    st.session_state.use_station_buffers = True
if "extra_buffer" not in st.session_state:
    st.session_state.extra_buffer = 0
if "hassle_weight" not in st.session_state:
    st.session_state.hassle_weight = 1.0
if "route_ver" not in st.session_state:
    st.session_state.route_ver = 0

# ---------------- HEADER ----------------
now_clock = datetime.now(SGT).strftime("%H:%M")
st.markdown(
    f"""
<div class="nav-bar">
<div class="brand-wrap">
<div class="brand-icon">🚇</div>
<div>
<div class="brand-title">SG Transit</div>
<div class="brand-sub">OneMap · Live LTA · Full Station Depth</div>
</div>
</div>
<div class="live-pill tnum"><span class="pulse-dot"></span>SGT {now_clock}</div>
</div>
""",
    unsafe_allow_html=True,
)

token, auth_err = get_onemap_token()
if auth_err:
    st.error(auth_err)
    st.stop()


def _load_and_rank_itineraries(itins, ref_dt, arrive_by=False, dest_label=""):
    if isinstance(ref_dt, str):
        ref_dt = datetime.fromisoformat(ref_dt)

    ws = st.session_state.walk_speed
    bs = st.session_state.bike_speed
    bl = st.session_state.bike_lock_min
    use_buf = st.session_state.use_station_buffers
    ext_buf = st.session_state.extra_buffer
    hw = st.session_state.hassle_weight

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(
                inject_live_bus_wait,
                parse_itinerary_to_legs(it, dest_label=dest_label),
                ref_dt, ws, use_buf, ext_buf, arrive_by, bs, bl,
            )
            for it in itins
        ]
        parsed = [f.result() for f in futures]

    paired = list(zip(itins, parsed))
    paired.sort(key=lambda pair: compute_route_score(pair[1], ws, use_buf, ext_buf, hw, bs, bl)[:2])
    paired = paired[:3]
    st.session_state.itineraries = [p[0] for p in paired]
    st.session_state.parsed_options = [p[1] for p in paired]


def _execute_route_search(start_ll, end_ll, orig_name, dest_name):
    today_sgt = datetime.now(SGT).date()
    ref_dt = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
    is_arr = st.session_state.time_mode == "Arrive By"
    with st.spinner("Finding routes & syncing live LTA buses..."):
        itins = fetch_onemap_routes(start_ll, end_ll, ref_dt.isoformat(), token, arrive_by=is_arr)
        if not itins and is_arr:
            itins = fetch_onemap_routes(start_ll, end_ll, ref_dt.isoformat(), token, arrive_by=False)
        if itins:
            _load_and_rank_itineraries(itins, ref_dt, arrive_by=is_arr, dest_label=dest_name)
            st.session_state.selected_itin_idx = 0
            st.session_state.active_legs = [dict(lg) for lg in st.session_state.parsed_options[0]]
            st.session_state.route_ver += 1
            st.session_state.calibration = None
            st.session_state.active_origin_name = orig_name
            st.session_state.active_dest_name = dest_name
            st.session_state.active_start_ll = start_ll
            st.session_state.active_end_ll = end_ll
            st.session_state.search_expanded = False

            st.query_params["s"] = start_ll
            st.query_params["e"] = end_ll
            st.query_params["fn"] = orig_name
            st.query_params["tn"] = dest_name
            st.query_params["t"] = st.session_state.depart_time.strftime("%H:%M")
            st.query_params["m"] = "arr" if is_arr else "dep"
            st.query_params["r"] = "0"
            return True
    return False


# ---------------- AUTO-RESTORE (SNAPSHOT FIRST, THEN URL) ----------------
if not st.session_state.itineraries and not st.session_state.get("snapshot_checked"):
    st.session_state.snapshot_checked = True
    load_trip_snapshot(max_age_hours=6)

if not st.session_state.itineraries and not st.session_state.get("restored_from_url"):
    if "s" in qp and "e" in qp:
        st.session_state.restored_from_url = True
        try:
            saved_t = qp.get("t", "")
            if saved_t and ":" in saved_t:
                hh, mm = map(int, saved_t.split(":")[:2])
                st.session_state.depart_time = time(hh, mm)
            today_sgt = datetime.now(SGT).date()
            ref_dt = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
            is_arr = st.session_state.time_mode == "Arrive By"
            itins = fetch_onemap_routes(qp["s"], qp["e"], ref_dt.isoformat(), token, arrive_by=is_arr)
            if itins:
                _load_and_rank_itineraries(itins, ref_dt, arrive_by=is_arr, dest_label=qp.get("tn", ""))
                r_idx = min(int(qp.get("r", "0")), len(st.session_state.itineraries) - 1)
                st.session_state.selected_itin_idx = r_idx
                st.session_state.active_legs = [dict(lg) for lg in st.session_state.parsed_options[r_idx]]
                st.session_state.route_ver += 1
                st.session_state.search_expanded = False
        except Exception:
            pass

# ---------------- SEARCH PANEL ----------------
def _format_place_option(x):
    name = clean_stop_name(x["SEARCHVAL"]) if x.get("SOURCE") == "OneMap" else x["SEARCHVAL"]
    postal = x.get("POSTAL", "NIL")
    return f"{name} ({postal})" if postal and postal != "NIL" else name


if st.session_state.itineraries and not st.session_state.search_expanded:
    bar_c1, bar_c2, bar_c3 = st.columns([4.0, 0.75, 1.15])
    orig_lbl = clean_stop_name(st.session_state.active_origin_name) or "Origin"
    dest_lbl = clean_stop_name(st.session_state.active_dest_name) or "Destination"
    mode_prefix = "Arrive by" if st.session_state.time_mode == "Arrive By" else "Leave"
    with bar_c1:
        st.markdown(
            f"<div class='summary-bar'><span>{orig_lbl} → {dest_lbl}</span>"
            f"<span class='tnum' style='opacity:0.75; white-space:nowrap;'>{mode_prefix} {st.session_state.depart_time.strftime('%H:%M')}</span></div>",
            unsafe_allow_html=True,
        )
    with bar_c2:
        can_rev = bool(st.session_state.active_start_ll and st.session_state.active_end_ll)
        if st.button("⇄", help="1-Tap Return Trip", disabled=not can_rev, use_container_width=True):
            now_sgt = datetime.now(SGT)
            st.session_state.depart_time = time(now_sgt.hour, now_sgt.minute)
            st.session_state.time_mode = "Leave At"
            ok = _execute_route_search(
                st.session_state.active_end_ll,
                st.session_state.active_start_ll,
                st.session_state.active_dest_name,
                st.session_state.active_origin_name,
            )
            if ok:
                st.rerun()
    with bar_c3:
        if st.button("Modify", use_container_width=True):
            st.session_state.origin_text = st.session_state.active_origin_name
            st.session_state.dest_text = st.session_state.active_dest_name
            st.session_state.search_expanded = True
            st.rerun()
else:
    with st.container(border=True):
        origin_query = st.text_input(
            "From",
            key="origin_text",
            placeholder="🟢 From (place, postal, or lat,lon)",
            label_visibility="collapsed",
        )
        origin_matches = search_places(origin_query, token) if origin_query else []
        origin_choice = None
        if origin_matches:
            origin_choice = st.selectbox(
                "Start match",
                origin_matches,
                format_func=_format_place_option,
                label_visibility="collapsed",
            )

        dest_query = st.text_input(
            "To",
            key="dest_text",
            placeholder="🔴 To (place, postal, or lat,lon)",
            label_visibility="collapsed",
        )
        dest_matches = search_places(dest_query, token) if dest_query else []
        dest_choice = None
        if dest_matches:
            dest_choice = st.selectbox(
                "Dest match",
                dest_matches,
                format_func=_format_place_option,
                label_visibility="collapsed",
            )

        tm_sel = st.segmented_control(
            "Timing Mode",
            options=["Leave At", "Arrive By"],
            default=st.session_state.time_mode,
            label_visibility="collapsed",
            selection_mode="single",
        )
        if tm_sel:
            st.session_state.time_mode = tm_sel

        a1, a2, a3, a4 = st.columns([2.0, 1.0, 0.9, 2.3])
        with a1:
            dep_t = st.time_input("Time", value=st.session_state.depart_time, step=60, label_visibility="collapsed")
            st.session_state.depart_time = dep_t
        with a2:
            if st.button("Now", use_container_width=True):
                now_sgt = datetime.now(SGT)
                st.session_state.depart_time = time(now_sgt.hour, now_sgt.minute)
                st.session_state.time_mode = "Leave At"
                st.rerun()
        with a3:
            if st.button("⇄", help="Swap Start & Destination", use_container_width=True):
                st.session_state.origin_text, st.session_state.dest_text = (
                    st.session_state.dest_text,
                    st.session_state.origin_text,
                )
                st.rerun()
        with a4:
            fetch_clicked = st.button(
                "Find Routes",
                type="primary",
                disabled=not (origin_choice and dest_choice),
                use_container_width=True,
            )

    if fetch_clicked and origin_choice and dest_choice:
        start_ll = f"{origin_choice['LATITUDE']},{origin_choice['LONGITUDE']}"
        end_ll = f"{dest_choice['LATITUDE']},{dest_choice['LONGITUDE']}"
        try:
            if _execute_route_search(start_ll, end_ll, origin_choice["SEARCHVAL"], dest_choice["SEARCHVAL"]):
                st.rerun()
            else:
                st.warning("No public transport routes returned.")
        except Exception as e:
            st.error(f"Routing error: {e}")

# ---------------- 3-COLUMN ROUTE COMPARISON GRID ----------------
if st.session_state.itineraries and st.session_state.parsed_options:
    ws = st.session_state.walk_speed
    bs = st.session_state.bike_speed
    bl = st.session_state.bike_lock_min
    use_buf = st.session_state.use_station_buffers
    ext_buf = st.session_state.extra_buffer
    hw = st.session_state.hassle_weight

    ranked = []
    for idx, legs_opt in enumerate(st.session_state.parsed_options):
        legs_eval = st.session_state.active_legs if idx == st.session_state.selected_itin_idx else legs_opt
        score, final_mins, raw_transfers = compute_route_score(legs_eval, ws, use_buf, ext_buf, hw, bs, bl)
        icons = " → ".join(
            f"{MODE_STYLE[lg['mode']]['icon']}{lg['route']}"
            for lg in legs_eval
            if lg["mode"] != "WALK"
        )
        ranked.append((score, final_mins, raw_transfers, idx, icons))

    ranked.sort(key=lambda x: (x[0], x[1]))

    opt_cols = st.columns(len(ranked))
    for rank, (_, final_mins, raw_transfers, orig_idx, icons) in enumerate(ranked):
        is_sel = orig_idx == st.session_state.selected_itin_idx
        chg_txt = "Direct" if raw_transfers == 0 else f"{raw_transfers} chg"
        btn_label = f"#{rank + 1} · {final_mins}m · {chg_txt}\n{icons}"
        with opt_cols[rank]:
            if st.button(
                btn_label,
                key=f"opt_btn_{orig_idx}",
                type="primary" if is_sel else "secondary",
                use_container_width=True,
            ):
                if not is_sel:
                    st.session_state.selected_itin_idx = orig_idx
                    st.session_state.active_legs = [dict(lg) for lg in st.session_state.parsed_options[orig_idx]]
                    st.session_state.route_ver += 1
                    st.session_state.calibration = None
                    st.query_params["r"] = str(orig_idx)
                    st.rerun()

# ---------------- COMPACT 4-BUTTON POPOVER TOOLBAR ----------------
if st.session_state.active_legs:
    rv = st.session_state.route_ver
    transit_stop_options = []
    walk_leg_indices = []
    route_rail_lines = set()

    for l_idx, lg in enumerate(st.session_state.active_legs):
        if lg["mode"] == "WALK" and not is_internal_rail_walk(st.session_state.active_legs, l_idx):
            walk_leg_indices.append(l_idx)
        elif lg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
            if lg["mode"] in ["SUBWAY", "TRAM"] and lg.get("route"):
                route_rail_lines.add(str(lg["route"]).upper()[:2])
            if lg.get("stops"):
                icon = MODE_STYLE[lg["mode"]]["icon"]
                for stp in lg["stops"]:
                    transit_stop_options.append(
                        {
                            "leg_idx": l_idx,
                            "mode": lg["mode"],
                            "icon": icon,
                            "route": lg["route"],
                            "stop_name": stp["name"],
                            "rem_min": stp["rem_min"],
                            "to_name": lg["to_name"],
                        }
                    )

    # Live MRT Disruption Banner (only shown if a line in your active route is disrupted)
    if route_rail_lines:
        active_alerts = [a for a in fetch_lta_train_alerts() if a["line"] in route_rail_lines]
        for al in active_alerts:
            st.error(f"🚨 **MRT Alert ({al['line']} Line):** Disruption reported — {al['stations']} ({al['direction']})")

    active_bikes = sum(1 for i in walk_leg_indices if st.session_state.active_legs[i].get("use_bike"))
    tb1, tb2, tb3, tb4 = st.columns(4)

    with tb1:
        cal_lbl = "📍 Synced" if st.session_state.calibration else "📍 Sync"
        with st.popover(cal_lbl, use_container_width=True):
            if transit_stop_options:
                sel_stp = st.selectbox(
                    "Current stop or station",
                    transit_stop_options,
                    format_func=lambda x: f"{x['icon']} {x['route']} · {x['stop_name']} ({x['rem_min']}m left)",
                )
                bc1, bc2 = st.columns([2, 1])
                if bc1.button("Sync Now", type="primary", use_container_width=True):
                    st.session_state.calibration = {
                        "leg_idx": sel_stp["leg_idx"],
                        "mode": sel_stp["mode"],
                        "route": sel_stp["route"],
                        "stop_name": sel_stp["stop_name"],
                        "rem_min": sel_stp["rem_min"],
                        "cal_dt": datetime.now(SGT),
                    }
                    fetch_lta_stop_data.clear()
                    st.rerun()
                if bc2.button("Reset", disabled=(st.session_state.calibration is None), use_container_width=True):
                    st.session_state.calibration = None
                    st.rerun()
            else:
                st.caption("No transit legs to calibrate.")

    with tb2:
        bike_lbl = f"🚲 Bike ({active_bikes})" if active_bikes else "🚲 Bike"
        with st.popover(bike_lbl, use_container_width=True):
            if walk_leg_indices:
                st.caption("Toggle cycling to replace any walking leg:")
                for w_idx in walk_leg_indices:
                    w_leg = st.session_state.active_legs[w_idx]
                    w_m = max(1, round(w_leg["duration"] / st.session_state.walk_speed))
                    c_m = compute_cycle_minutes(
                        w_leg.get("dist_m", 0),
                        st.session_state.bike_speed,
                        st.session_state.bike_lock_min,
                    )
                    lbl = f"To {w_leg['to_name']} ({w_leg.get('dist_m', 0)}m) · {w_m}m → {c_m}m"
                    w_leg["use_bike"] = st.checkbox(
                        lbl,
                        value=bool(w_leg.get("use_bike", False)),
                        key=f"bike_tog_{rv}_{w_idx}",
                    )
                st.divider()
                st.slider(
                    "Pavement Speed (km/h)",
                    min_value=8.0,
                    max_value=20.0,
                    step=0.5,
                    key="bike_speed",
                    help="Average city pavement speed. Traffic lights (~30s/350m) are added automatically.",
                )
                st.number_input("Unlock + Lock Overhead (m)", min_value=0, max_value=6, step=1, key="bike_lock_min")
            else:
                st.caption("No walking legs in this route.")

    with tb3:
        with st.popover("⚙️ Pace", use_container_width=True):
            walk_speed = st.slider("Walk Speed (1.2x = faster)", 0.70, 1.50, step=0.05, key="walk_speed")
            use_station_buffers = st.checkbox("MRT Entry/Exit Buffers", key="use_station_buffers")
            extra_buffer = st.number_input("Extra Safety Buffer (m)", 0, 30, step=1, key="extra_buffer")
            st.slider(
                "Transfer Hassle (0 = pure fastest)",
                0.0, 2.0, step=0.25, key="hassle_weight",
                help="Sorting weight only (never added to displayed duration).",
            )

    with tb4:
        with st.popover("✏️ Edit", use_container_width=True):
            for idx, leg in enumerate(st.session_state.active_legs):
                st.markdown(f"**{idx + 1}. {leg['title']}**")
                ec1, ec2, ec3 = st.columns(3)
                leg["duration"] = ec1.number_input("Travel", 1, 180, int(leg["duration"]), key=f"ed_d_{rv}_{idx}")
                if leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
                    leg["wait"] = ec2.number_input("Wait", 0, 60, int(leg["wait"]), key=f"ed_w_{rv}_{idx}")
                    leg["headway"] = ec3.number_input("Headway", 0, 60, int(leg["headway"]), key=f"ed_h_{rv}_{idx}")
                if leg["mode"] in ["SUBWAY", "TRAM"]:
                    sc1, sc2 = st.columns(2)
                    leg["entry_buf"] = sc1.number_input("Entry", 0, 15, int(leg.get("entry_buf", 0)), key=f"ed_en_{rv}_{idx}")
                    leg["exit_buf"] = sc2.number_input("Exit", 0, 15, int(leg.get("exit_buf", 0)), key=f"ed_ex_{rv}_{idx}")

    # ---------------- TIMELINE COMPUTATION ----------------
    bike_speed = st.session_state.bike_speed
    bike_lock = st.session_state.bike_lock_min
    cal = st.session_state.calibration
    is_arrive_by = st.session_state.time_mode == "Arrive By"
    now_sgt = datetime.now(SGT)
    today_sgt = now_sgt.date()
    ref_dt = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
    active_list = st.session_state.active_legs

    if cal:
        cursor = cal["cal_dt"]
        start_leg_idx = cal["leg_idx"]
    elif is_arrive_by:
        est_total_mins = compute_legs_total_mins(active_list, walk_speed, use_station_buffers, extra_buffer, bike_speed, bike_lock)
        cursor = ref_dt - timedelta(minutes=est_total_mins)
        start_leg_idx = 0
    else:
        cursor = ref_dt
        start_leg_idx = 0

    leave_dt = cursor
    total_move = 0
    total_wait = 0
    worst_extra = 0
    timeline_blocks = []
    prop_segments = []

    for leg_idx in range(start_leg_idx, len(active_list)):
        leg = active_list[leg_idx]
        prev_leg = active_list[leg_idx - 1] if leg_idx > start_leg_idx else None
        next_leg = active_list[leg_idx + 1] if leg_idx + 1 < len(active_list) else None

        is_biked = leg["mode"] == "WALK" and leg.get("use_bike")
        display_mode = "BIKE" if is_biked else leg["mode"]
        style = MODE_STYLE.get(display_mode, MODE_STYLE["WALK"])
        badge_color = get_line_color(leg["route"], style["color"]) if leg["mode"] in ["SUBWAY", "TRAM"] else style["color"]
        is_cal_leg = bool(cal and leg_idx == cal["leg_idx"])

        # 1. MRT Station Entry or Interchange Transfer Buffer
        if use_station_buffers and not is_cal_leg and leg["mode"] in ["SUBWAY", "TRAM"]:
            stn_key = leg["from_name"].lower()
            is_interchange = prev_leg is not None and prev_leg["mode"] in ["SUBWAY", "TRAM"]
            from_internal_walk = leg_idx >= 2 and is_internal_rail_walk(active_list, leg_idx - 1)
            if is_interchange:
                ic_min = STATION_INTERCHANGE_BUFFERS.get(stn_key, 3)
                if ic_min > 0:
                    ic_end = cursor + timedelta(minutes=ic_min)
                    timeline_blocks.append(
                        {
                            "type": "connector",
                            "start": cursor,
                            "end": ic_end,
                            "duration": ic_min,
                            "icon": "🔄",
                            "color": "#8E44AD",
                            "title": f"Interchange walk at {leg['from_name']}",
                        }
                    )
                    cursor = ic_end
                    total_move += ic_min
            elif not from_internal_walk:
                ent_min = leg.get("entry_buf", 0)
                if ent_min > 0:
                    ent_end = cursor + timedelta(minutes=ent_min)
                    timeline_blocks.append(
                        {
                            "type": "connector",
                            "start": cursor,
                            "end": ent_end,
                            "duration": ent_min,
                            "icon": "🔽",
                            "color": "#5D6D7E",
                            "title": f"Enter {leg['from_name']} to platform",
                        }
                    )
                    cursor = ent_end
                    total_move += ent_min

        # 2. Main Leg (plus Wait before transit)
        if is_cal_leg:
            move_m = cal["rem_min"]
            wait_m = 0
            title_txt = f"{cal['stop_name']} → {leg['to_name']}"
            sub_txt = "Calibrated remaining ride"
        elif is_biked:
            move_m = compute_cycle_minutes(leg.get("dist_m", 0), bike_speed, bike_lock)
            wait_m = 0
            title_txt = f"Cycle to {leg['to_name']}"
            sub_txt = f"{leg.get('dist_m', 0)}m · {bike_speed:.1f} km/h + lights & {bike_lock}m lock"
        else:
            move_m = get_walk_or_bike_minutes(leg, walk_speed, bike_speed, bike_lock)
            wait_m = leg.get("wait", 0)
            title_txt = leg["title"]
            sub_txt = leg.get("subtitle", "")

        headway_m = leg.get("headway", 0)
        reach_stop_dt = cursor

        if wait_m > 0:
            w_end = cursor + timedelta(minutes=wait_m)
            live_tag = " (Live)" if leg.get("live_injected") else ""
            timeline_blocks.append(
                {
                    "type": "connector",
                    "start": cursor,
                    "end": w_end,
                    "duration": wait_m,
                    "icon": "⏱️",
                    "color": "#95A5A6",
                    "title": f"Wait for {leg['route'] or style['name']}{live_tag}",
                }
            )
            cursor = w_end
            total_wait += wait_m

        m_end = cursor + timedelta(minutes=move_m)
        badge_label = f"{style['icon']} {leg['route']}" if leg["route"] else f"{style['icon']} {style['name']}"
        prop_segments.append(f"<div style='flex:{move_m}; background:{badge_color};'></div>")
        timeline_blocks.append(
            {
                "type": "leg",
                "leg_idx": leg_idx,
                "is_cal_leg": is_cal_leg,
                "mode": leg["mode"],
                "route": leg["route"],
                "stop_code": leg["stop_code"],
                "reach_stop_dt": reach_stop_dt,
                "start": cursor,
                "end": m_end,
                "duration": move_m,
                "badge": badge_label,
                "color": badge_color,
                "title": title_txt,
                "sub": sub_txt,
            }
        )
        cursor = m_end
        total_move += move_m
        if not is_cal_leg and leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
            worst_extra += max(0, headway_m - wait_m)

        # 3. MRT Station Exit Buffer
        if use_station_buffers and leg["mode"] in ["SUBWAY", "TRAM"]:
            next_is_mrt = next_leg is not None and next_leg["mode"] in ["SUBWAY", "TRAM"]
            to_internal_walk = leg_idx + 2 < len(active_list) and is_internal_rail_walk(active_list, leg_idx + 1)
            if not next_is_mrt and not to_internal_walk:
                ext_min = leg.get("exit_buf", 0)
                if ext_min > 0:
                    ext_end = cursor + timedelta(minutes=ext_min)
                    timeline_blocks.append(
                        {
                            "type": "connector",
                            "start": cursor,
                            "end": ext_end,
                            "duration": ext_min,
                            "icon": "🔼",
                            "color": "#5D6D7E",
                            "title": f"Exit {leg['to_name']} to street",
                        }
                    )
                    cursor = ext_end
                    total_move += ext_min

    if extra_buffer > 0:
        b_end = cursor + timedelta(minutes=extra_buffer)
        timeline_blocks.append(
            {
                "type": "connector",
                "start": cursor,
                "end": b_end,
                "duration": extra_buffer,
                "icon": "🛡️",
                "color": "#7F8C8D",
                "title": "Personal safety buffer",
            }
        )
        cursor = b_end
        total_wait += extra_buffer

    total_mins = total_move + total_wait
    arrive_real = cursor
    best_mins = total_move + extra_buffer
    worst_mins = total_mins + worst_extra

    if cal:
        cal_icon = MODE_STYLE.get(cal["mode"], MODE_STYLE["SUBWAY"])["icon"]
        target_note = ""
        if is_arrive_by:
            delta_m = round((ref_dt - arrive_real).total_seconds() / 60)
            if delta_m >= 0:
                target_note = f" · ✅ **{delta_m}m early** for {ref_dt.strftime('%H:%M')} target"
            else:
                target_note = f" · ⚠️ **{abs(delta_m)}m late** for {ref_dt.strftime('%H:%M')} target"
        st.info(
            f"📍 Synced on **{cal_icon} {cal['route']}** at **{cal['stop_name']}** "
            f"({cal['cal_dt'].strftime('%H:%M')}){target_note}"
        )

    # ---------------- HERO ARRIVAL / DEPARTURE DASHBOARD ----------------
    if is_arrive_by and not cal:
        leave_safe = ref_dt - timedelta(minutes=worst_mins)
        leave_latest = ref_dt - timedelta(minutes=best_mins)
        mins_until_leave = round((leave_dt - now_sgt).total_seconds() / 60)
        rel_leave = f" · {fmt_rel_mins(mins_until_leave)}" if 0 < mins_until_leave < 360 else ""
        st.markdown(
            f"""
<div class="hero-grid">
<div class="hero-card">
<div class="hero-lbl">🛡️ Safe Leave</div>
<div class="hero-time">{leave_safe.strftime('%H:%M')}</div>
<div class="hero-sub">If missed ({worst_mins}m)</div>
</div>
<div class="hero-card hero-card-main">
<div class="hero-lbl">🎯 Leave By</div>
<div class="hero-time">{leave_dt.strftime('%H:%M')}</div>
<div class="hero-sub">{total_mins} min{rel_leave}</div>
</div>
<div class="hero-card">
<div class="hero-lbl">🏁 Target</div>
<div class="hero-time">{ref_dt.strftime('%H:%M')}</div>
<div class="hero-sub">Arrive by</div>
</div>
</div>
<div class="split-bar-wrap">
<div class="prop-bar">{''.join(prop_segments)}</div>
<div class="split-labels">
<span>⚡ <strong>Cut It Close:</strong> <span class="tnum">{leave_latest.strftime('%H:%M')}</span> ({best_mins}m)</span>
<span><strong>Move:</strong> {total_move}m · <strong>Wait:</strong> {total_wait}m</span>
</div>
</div>
""",
            unsafe_allow_html=True,
        )
    else:
        start_lbl = "Synced Now" if cal else "Leave"
        arrive_best = leave_dt + timedelta(minutes=best_mins)
        arrive_worst = arrive_real + timedelta(minutes=worst_extra)
        mins_until_arr = round((arrive_real - now_sgt).total_seconds() / 60)
        rel_arr = f" · {fmt_rel_mins(mins_until_arr)}" if 0 < mins_until_arr < 360 else ""
        st.markdown(
            f"""
<div class="hero-grid">
<div class="hero-card">
<div class="hero-lbl">{start_lbl}</div>
<div class="hero-time">{leave_dt.strftime('%H:%M')}</div>
<div class="hero-sub">SGT</div>
</div>
<div class="hero-card hero-card-main">
<div class="hero-lbl">🎯 Realistic</div>
<div class="hero-time">{arrive_real.strftime('%H:%M')}</div>
<div class="hero-sub">{total_mins}m{rel_arr}</div>
</div>
<div class="hero-card">
<div class="hero-lbl">😬 If Missed</div>
<div class="hero-time">{arrive_worst.strftime('%H:%M')}</div>
<div class="hero-sub">{worst_mins} min total</div>
</div>
</div>
<div class="split-bar-wrap">
<div class="prop-bar">{''.join(prop_segments)}</div>
<div class="split-labels">
<span>⚡ <strong>Best Case:</strong> <span class="tnum">{arrive_best.strftime('%H:%M')}</span> ({best_mins}m)</span>
<span><strong>Move:</strong> {total_move}m · <strong>Wait:</strong> {total_wait}m</span>
</div>
</div>
""",
            unsafe_allow_html=True,
        )

    # ---------------- VERTICAL TRANSIT TIMELINE RAIL ----------------
    for blk in timeline_blocks:
        if blk["type"] == "connector":
            st.markdown(
                f"""
<div class="tl-item">
<div class="tl-rail">
<div class="tl-dot-sm" style="background:{blk['color']};"></div>
<div class="tl-line"></div>
</div>
<div class="tl-content">
<div class="connector-pill">
<span>{blk['icon']} {blk['title']}</span>
<span class="tnum" style="opacity:0.78; font-weight:600;">{blk['start'].strftime('%H:%M')} · +{blk['duration']}m</span>
</div>
</div>
</div>
""",
                unsafe_allow_html=True,
            )
        else:
            sub_txt = f" · {blk['sub']}" if blk["sub"] else ""
            is_live_bus = blk["mode"] == "BUS" and blk["stop_code"] and not blk.get("is_cal_leg")
            live_strip_html = ""
            bus_window = []
            bus_all_before = False
            bus_err = None

            if is_live_bus:
                arrivals, bus_err = fetch_lta_bus_arrivals(blk["stop_code"], blk["route"])
                if arrivals and not bus_err:
                    bus_window, bus_all_before = select_chronological_bus_window(arrivals, blk["reach_stop_dt"])
                    likely_item = next((w for w in bus_window if w["is_likely"]), None)
                    if likely_item:
                        b = likely_item["bus"]
                        d_min = max(0, round((b["eta_dt"] - blk["reach_stop_dt"]).total_seconds() / 60))
                        load_t = LOAD_LABELS.get(b["load"], b["type"])
                        est_tag = " (Est)" if b.get("est") else ""
                        live_strip_html = (
                            f"<div class='live-bus-strip'>"
                            f"<span>📡 Next Bus{est_tag}: <strong class='tnum'>{b['eta_dt'].strftime('%H:%M')}</strong> ({d_min}m wait)</span>"
                            f"<span>{load_t}</span>"
                            f"</div>"
                        )

            st.markdown(
                f"""
<div class="tl-item">
<div class="tl-rail">
<div class="tl-dot" style="background:{blk['color']}; box-shadow: 0 0 0 3px {blk['color']}33;"></div>
<div class="tl-line"></div>
</div>
<div class="tl-content">
<div class="leg-box" style="border-left: 3px solid {blk['color']};">
<div class="leg-header">
<div style="display:flex; align-items:center; gap:8px;">
<span class="mode-badge" style="background:{blk['color']}22; color:{blk['color']};">{blk['badge']}</span>
<span class="leg-clock">{blk['start'].strftime('%H:%M')} → {blk['end'].strftime('%H:%M')}</span>
</div>
<span class="leg-dur-pill">{blk['duration']}m</span>
</div>
<div class="leg-name">{blk['title']}</div>
<div class="leg-meta">{blk['end'].strftime('%H:%M')} arrive{sub_txt}</div>{live_strip_html}
</div>
</div>
</div>
""",
                unsafe_allow_html=True,
            )

            if is_live_bus:
                reach_str = blk["reach_stop_dt"].strftime("%H:%M")
                with st.expander(f"Change Bus {blk['route']} / Refresh (Reach @ {reach_str})", expanded=False):
                    if bus_err:
                        st.warning(bus_err)
                    elif not bus_window:
                        st.info("No active live buses reported right now.")
                    else:
                        if bus_all_before:
                            st.caption(f"ℹ️ Live LTA buses arrive before **{reach_str}** — projecting upcoming buses from live headway.")

                        cols = st.columns(len(bus_window))
                        for w_i, item in enumerate(bus_window):
                            b = item["bus"]
                            diff_min = round((b["eta_dt"] - blk["reach_stop_dt"]).total_seconds() / 60)
                            if diff_min < 0:
                                rel_txt = f"{abs(diff_min)}m early"
                            elif diff_min == 0:
                                rel_txt = "On arrival"
                            else:
                                rel_txt = f"{diff_min}m wait"

                            load_txt = LOAD_LABELS.get(b["load"], "")
                            card_cls = "bus-card bus-card-likely" if item["is_likely"] else "bus-card"

                            with cols[w_i]:
                                st.markdown(
                                    f"""
<div class="{card_cls}">
<div class="bus-role">{item['role']}</div>
<div class="bus-eta">{b['eta_dt'].strftime('%H:%M')}</div>
<div class="bus-wait">{rel_txt}</div>
<div class="bus-info">{load_txt} · {b['type']}</div>
</div>
""",
                                    unsafe_allow_html=True,
                                )
                                if st.button(
                                    "Select",
                                    key=f"pick_bus_{blk['leg_idx']}_{w_i}",
                                    use_container_width=True,
                                ):
                                    st.session_state.active_legs[blk["leg_idx"]]["wait"] = max(0, diff_min)
                                    st.session_state.active_legs[blk["leg_idx"]]["live_injected"] = True
                                    st.rerun()

                        if st.button("🔄 Refresh Bus ETAs", key=f"ref_bus_{blk['leg_idx']}"):
                            fetch_lta_stop_data.clear()
                            st.rerun()

                        stop_map, _ = fetch_lta_stop_data(blk["stop_code"])
                        other_buses = []
                        if stop_map:
                            for svc_no, svc_arrivals in stop_map.items():
                                if svc_no == str(blk["route"]):
                                    continue
                                next_eta = next(
                                    (b["eta_dt"] for b in svc_arrivals if b["eta_dt"] >= blk["reach_stop_dt"] - timedelta(minutes=1)),
                                    None,
                                )
                                if next_eta:
                                    wait_m = max(0, round((next_eta - blk["reach_stop_dt"]).total_seconds() / 60))
                                    other_buses.append((wait_m, next_eta, svc_no))

                        other_buses.sort(key=lambda x: (x[0], x[2]))
                        if other_buses:
                            st.divider()
                            st.caption(f"Other buses at {blk['stop_code']} (tap to switch if same corridor):")
                            o_cols = st.columns(3)
                            for o_i, (o_wait, o_eta, o_svc) in enumerate(other_buses[:6]):
                                with o_cols[o_i % 3]:
                                    if st.button(
                                        f"🚌 {o_svc} · {o_eta.strftime('%H:%M')} ({o_wait}m)",
                                        key=f"sw_bus_{blk['leg_idx']}_{o_svc}",
                                        use_container_width=True,
                                    ):
                                        st.session_state.active_legs[blk["leg_idx"]]["route"] = o_svc
                                        st.session_state.active_legs[blk["leg_idx"]]["wait"] = o_wait
                                        st.session_state.active_legs[blk["leg_idx"]]["live_injected"] = True
                                        st.rerun()

    # Terminal Arrival Anchor Node
    final_dest_lbl = clean_stop_name(st.session_state.active_dest_name) or "Destination"
    st.markdown(
        f"""
<div class="tl-item">
<div class="tl-rail">
<div class="tl-dot" style="background:#2ECC71; box-shadow: 0 0 0 3px #2ECC7133;"></div>
</div>
<div class="tl-content">
<div class="arrive-pill">
<span>🏁 Arrive at {final_dest_lbl}</span>
<span class="tnum">{arrive_real.strftime('%H:%M')}</span>
</div>
</div>
</div>
""",
        unsafe_allow_html=True,
    )

save_trip_snapshot()

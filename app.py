import re
import time as pytime
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
import requests
import streamlit as st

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

# ---------------- DESIGN SYSTEM & CSS ----------------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}

.block-container {
    padding-top: 0.9rem;
    padding-bottom: 4rem;
    max-width: 640px;
}

#MainMenu, footer, header { visibility: hidden; }

.tnum {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
    font-variant-numeric: tabular-nums;
}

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

.summary-bar {
    background: rgba(128, 128, 128, 0.07);
    border: 1px solid rgba(128, 128, 128, 0.16);
    border-radius: 12px; padding: 8px 12px;
    font-size: 0.84rem; font-weight: 600;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
}

.mode-badge {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 2px 8px; border-radius: 7px;
    font-size: 0.73rem; font-weight: 700; letter-spacing: 0.01em; white-space: nowrap;
}

.hero-grid {
    display: grid; grid-template-columns: 1fr 1.25fr 1fr;
    gap: 10px; margin: 6px 0 10px 0;
}
.hero-card {
    background: rgba(128, 128, 128, 0.06);
    border: 1px solid rgba(128, 128, 128, 0.15);
    border-radius: 16px; padding: 11px 10px; text-align: center;
}
.hero-card-main {
    background: linear-gradient(180deg, rgba(52, 152, 219, 0.15) 0%, rgba(52, 152, 219, 0.05) 100%);
    border: 1.5px solid rgba(52, 152, 219, 0.55);
    box-shadow: 0 6px 20px rgba(52, 152, 219, 0.12);
}
.hero-lbl {
    font-size: 0.68rem; text-transform: uppercase;
    letter-spacing: 0.06em; opacity: 0.68; font-weight: 700;
}
.hero-time {
    font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums;
    font-size: 1.45rem; font-weight: 700; letter-spacing: -0.03em; margin: 3px 0 1px 0;
}
.hero-card-main .hero-time { font-size: 1.62rem; }
.hero-sub { font-size: 0.72rem; opacity: 0.76; font-weight: 600; }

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
        s = s.title()
        for abbr in [
            "Mrt", "Lrt", "Stn", "Opp", "Bef", "Aft", "Blk", "Ctrl",
            "Int", "Ter", "Rd", "Ave", "Dr", "Pk", "Sq", "Bt", "Tg", "Kg", "Jln", "Lor", "Upp",
        ]:
            rep = abbr.upper() if abbr in ["Mrt", "Lrt"] else abbr
            s = s.replace(f" {abbr} ", f" {rep} ")
            if s.startswith(f"{abbr} "):
                s = rep + s[len(abbr):]
            if s.endswith(f" {abbr}"):
                s = s[: -len(abbr)] + rep
    return s


def lookup_station_buffer(cleaned_name, mode):
    key = cleaned_name.lower().strip()
    if key in STATION_BUFFERS:
        return STATION_BUFFERS[key]
    return 1 if mode == "TRAM" or key.endswith(" lrt") else 2


def get_line_color(route_code, default_color):
    prefix = "".join(ch for ch in str(route_code).upper() if ch.isalpha())[:2]
    return MRT_LINE_COLORS.get(prefix, default_color)


def compute_cycle_minutes(dist_m, bike_speed_kmh, bike_lock_min):
    """Pavement cycling duration including urban SG traffic lights (~30s per 350m) & unlock/lock time."""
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
def get_onemap_token():
    email = st.secrets.get("ONEMAP_EMAIL", "")
    password = st.secrets.get("ONEMAP_PASSWORD", "")
    if not email or not password:
        return None, "Missing ONEMAP_EMAIL or ONEMAP_PASSWORD in Streamlit Secrets."

    cached = st.session_state.get("onemap_token_data")
    if cached and cached["expiry"] > pytime.time() + 300:
        return cached["token"], None

    try:
        resp = requests.post(
            "https://www.onemap.gov.sg/api/auth/post/getToken",
            json={"email": email, "password": password},
            timeout=12,
        )
        resp.raise_for_status()
        data = resp.json()
        token = data.get("access_token")
        expiry = int(data.get("expiry_timestamp", pytime.time() + 86400))
        if not token:
            return None, f"OneMap auth failed: {data}"
        st.session_state["onemap_token_data"] = {"token": token, "expiry": expiry}
        return token, None

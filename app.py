import time as pytime
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
import requests
import streamlit as st

SGT = ZoneInfo("Asia/Singapore")

st.set_page_config(
    page_title="SG Transit Estimator",
    page_icon="🚇",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ---------------- NETWORK-WIDE MRT STATION BUFFERS (MINUTES) ----------------
# Grouped by structural depth (Street Entrance <-> Platform Doors).
# Move any station between tiers below to match your personal Apple Watch timings.
_MRT_TIERS = {
    # 1 min: Elevated / At-grade viaduct stations
    1: [
        "jurong east", "bukit batok", "bukit gombak", "choa chu kang", "yew tee",
        "kranji", "marsiling", "admiralty", "sembawang", "canberra", "yishun",
        "khatib", "yio chu kang", "ang mo kio", "pasir ris", "simei",
        "tanah merah", "bedok", "kembangan", "eunos", "aljunied", "kallang",
        "redhill", "queenstown", "commonwealth", "dover", "clementi",
        "chinese garden", "lakeside", "boon lay", "pioneer", "joo koon",
        "gul circle", "tuas crescent", "tuas west road", "tuas link",
    ],
    # 2 min: Standard underground (B2) & elevated-to-underground interchanges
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
    # 3 min: Deep underground (B3-B4), long terminal walks & busy interchanges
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
    # 4 min: Ultra-deep (35m-43m) & mega multi-line interchanges
    4: [
        "bencoolen", "promenade", "bras basah", "chinatown", "dhoby ghaut",
        "outram park", "orchard",
    ],
}

STATION_BUFFERS = {f"{stn} mrt": mins for mins, names in _MRT_TIERS.items() for stn in names}

# Platform-to-platform transfer times when changing between two consecutive MRT/LRT lines
STATION_INTERCHANGE_BUFFERS = {
    # Cross-platform / short escalator transfers
    "city hall mrt": 1,
    "raffles place mrt": 1,
    "bayfront mrt": 1,
    "tanah merah mrt": 1,
    "jurong east mrt": 2,
    # Standard underground linkway transfers
    "bishan mrt": 3,
    "paya lebar mrt": 3,
    "buona vista mrt": 3,
    "harbourfront mrt": 3,
    "little india mrt": 3,
    "stevens mrt": 3,
    "macpherson mrt": 3,
    "caldecott mrt": 3,
    "expo mrt": 3,
    "sungei bedok mrt": 3,
    "woodlands mrt": 3,
    "promenade mrt": 3,
    # Long / multi-level / out-of-station transfers
    "botanic gardens mrt": 4,
    "bugis mrt": 4,
    "chinatown mrt": 4,
    "marina bay mrt": 4,
    "newton mrt": 4,
    "orchard mrt": 4,
    "serangoon mrt": 4,
    "bukit panjang mrt": 4,
    "dhoby ghaut mrt": 5,
    "outram park mrt": 5,
    "tampines mrt": 5,  # Out-of-station tap transfer between EWL and DTL
}

# ---------------- CUSTOM AESTHETIC CSS ----------------
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.25rem;
        padding-bottom: 3.5rem;
        max-width: 660px;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}

    .app-header { margin-bottom: 0.75rem; }
    .app-title { font-size: 1.55rem; font-weight: 800; letter-spacing: -0.02em; margin: 0; }
    .app-sub { font-size: 0.85rem; opacity: 0.65; margin-top: 2px; }

    .route-preview-card {
        background: rgba(128, 128, 128, 0.07);
        border: 1px solid rgba(128, 128, 128, 0.18);
        border-radius: 14px;
        padding: 12px 15px;
        margin-top: 8px;
        margin-bottom: 14px;
    }
    .route-leg-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 6px 0;
        border-bottom: 1px dashed rgba(128, 128, 128, 0.16);
        font-size: 0.88rem;
        gap: 8px;
    }
    .route-leg-row:last-child { border-bottom: none; padding-bottom: 0; }
    .route-leg-row:first-child { padding-top: 0; }
    .pill {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 700;
        white-space: nowrap;
    }
    .code-tag {
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 0.74rem;
        opacity: 0.7;
        background: rgba(128, 128, 128, 0.14);
        padding: 1px 5px;
        border-radius: 5px;
    }

    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 10px;
        margin: 10px 0 8px 0;
    }
    .kpi-box {
        background: rgba(128, 128, 128, 0.07);
        border: 1px solid rgba(128, 128, 128, 0.16);
        border-radius: 14px;
        padding: 11px 12px;
        text-align: center;
    }
    .kpi-box-primary {
        border: 1.5px solid #3498DB;
        background: rgba(52, 152, 219, 0.09);
    }
    .kpi-label {
        font-size: 0.73rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        opacity: 0.68;
        font-weight: 600;
    }
    .kpi-val {
        font-size: 1.45rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        margin: 2px 0;
    }
    .kpi-delta { font-size: 0.76rem; opacity: 0.78; font-weight: 600; }
    .meta-strip {
        display: flex;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 0.8rem;
        opacity: 0.78;
        background: rgba(128, 128, 128, 0.05);
        padding: 7px 12px;
        border-radius: 10px;
        margin-bottom: 14px;
    }

    .leg-card {
        border-left: 4px solid #4A90E2;
        background: rgba(128, 128, 128, 0.06);
        padding: 11px 14px;
        border-radius: 0 12px 12px 0;
        margin-bottom: 8px;
    }
    .leg-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
    .leg-title { font-size: 0.93rem; font-weight: 700; line-height: 1.3; }
    .leg-sub { font-size: 0.8rem; opacity: 0.72; margin-top: 4px; }
    .leg-dur { font-size: 0.92rem; font-weight: 800; white-space: nowrap; opacity: 0.9; }

    .bus-slot {
        border: 1px solid rgba(128, 128, 128, 0.22);
        border-radius: 12px;
        padding: 10px 8px;
        text-align: center;
        margin-bottom: 6px;
        background: rgba(128, 128, 128, 0.04);
    }
    .bus-slot-likely {
        border: 2px solid #F39C12;
        background: rgba(243, 156, 18, 0.11);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

MODE_STYLE = {
    "WALK": {"icon": "🚶", "color": "#2ECC71", "name": "Walk"},
    "BUS": {"icon": "🚌", "color": "#F39C12", "name": "Bus"},
    "SUBWAY": {"icon": "🚇", "color": "#3498DB", "name": "MRT"},
    "TRAM": {"icon": "🚊", "color": "#9B59B6", "name": "LRT"},
}

MRT_LINE_COLORS = {
    "NS": "#D42E12",
    "EW": "#009645",
    "CG": "#009645",
    "NE": "#9900AA",
    "CC": "#FA9E0D",
    "CE": "#FA9E0D",
    "DT": "#005EC4",
    "TE": "#9D5B25",
    "BP": "#748477",
    "SK": "#748477",
    "PG": "#748477",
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
    except Exception as e:
        return None, f"OneMap authentication error: {e}"


def search_onemap_places(query, token):
    if not query.strip():
        return []
    try:
        resp = requests.get(
            "https://www.onemap.gov.sg/api/common/elastic/search",
            headers={"Authorization": token},
            params={
                "searchVal": query.strip(),
                "returnGeom": "Y",
                "getAddrDetails": "Y",
                "pageNum": 1,
            },
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json().get("results", [])[:6]
    except Exception:
        return []


def fetch_onemap_routes(start_latlon, end_latlon, depart_dt, token, max_walk=1000):
    params = {
        "start": start_latlon,
        "end": end_latlon,
        "routeType": "pt",
        "date": depart_dt.strftime("%m-%d-%Y"),
        "time": depart_dt.strftime("%H:%M:%S"),
        "mode": "TRANSIT",
        "maxWalkDistance": str(max_walk),
        "numItineraries": "3",
    }
    resp = requests.get(
        "https://www.onemap.gov.sg/api/public/routingsvc/route",
        headers={"Authorization": token},
        params=params,
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get("plan", {}).get("itineraries", [])


@st.cache_data(ttl=20, show_spinner=False)
def fetch_lta_bus_arrivals(stop_code, service_no):
    lta_key = st.secrets.get("LTA_ACCOUNT_KEY", "")
    if not lta_key or not stop_code:
        return None, "Missing LTA_ACCOUNT_KEY in Streamlit Secrets."
    try:
        resp = requests.get(
            "https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival",
            headers={"AccountKey": lta_key, "accept": "application/json"},
            params={"BusStopCode": str(stop_code).strip(), "ServiceNo": str(service_no).strip()},
            timeout=8,
        )
        resp.raise_for_status()
        services = resp.json().get("Services", [])
        if not services:
            return [], None

        arrivals = []
        for slot in ["NextBus", "NextBus2", "NextBus3"]:
            bus = services[0].get(slot, {})
            eta_str = bus.get("EstimatedArrival", "")
            if eta_str:
                eta_dt = datetime.fromisoformat(eta_str).astimezone(SGT)
                arrivals.append(
                    {
                        "eta_dt": eta_dt,
                        "load": bus.get("Load", ""),
                        "type": bus.get("Type", ""),
                    }
                )
        arrivals.sort(key=lambda x: x["eta_dt"])
        return arrivals, None
    except Exception as e:
        return None, f"LTA API error: {e}"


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
        window.append({"role": "⏪ Earlier" + (" (Est.)" if b["est"] else ""), "is_likely": False, "bus": b})

    b_likely = extended[likely_idx]
    window.append({"role": "🎯 Most Likely" + (" (Est.)" if b_likely["est"] else ""), "is_likely": True, "bus": b_likely})

    b_next = extended[likely_idx + 1]
    window.append({"role": "⏩ Next" + (" (Est.)" if b_next["est"] else ""), "is_likely": False, "bus": b_next})

    if likely_idx == 0 and len(extended) >= 3:
        b_fol = extended[2]
        window.append({"role": "⏭️ Following" + (" (Est.)" if b_fol["est"] else ""), "is_likely": False, "bus": b_fol})

    return window, all_live_before


def render_route_preview_card(itin):
    rows_html = []
    for lg in itin.get("legs", []):
        mode = lg.get("mode", "WALK").upper()
        if mode not in MODE_STYLE:
            mode = "SUBWAY" if "RAIL" in mode else "WALK"

        dur_m = max(1, round(lg.get("duration", 60) / 60))
        from_obj = lg.get("from", {})
        to_obj = lg.get("to", {})
        f_name = clean_stop_name(from_obj.get("name", "Origin"))
        t_name = clean_stop_name(to_obj.get("name", "Destination"))
        f_code = from_obj.get("stopCode", "")
        t_code = to_obj.get("stopCode", "")
        route_short = lg.get("routeShortName") or lg.get("route") or ""

        if mode == "WALK":
            dist_m = round(lg.get("distance", 0))
            badge = "<span class='pill' style='background:#2ECC7122; color:#2ECC71;'>🚶 Walk</span>"
            desc = f"To <strong>{t_name}</strong> <span style='opacity:0.65;'>({dist_m}m)</span>"
        elif mode == "BUS":
            badge = f"<span class='pill' style='background:#F39C1222; color:#F39C12;'>🚌 {route_short}</span>"
            f_tag = f" <span class='code-tag'>{f_code}</span>" if f_code else ""
            t_tag = f" <span class='code-tag'>{t_code}</span>" if t_code else ""
            desc = f"<strong>{f_name}</strong>{f_tag} → <strong>{t_name}</strong>{t_tag}"
        else:
            l_col = get_line_color(route_short, "#3498DB")
            badge = f"<span class='pill' style='background:{l_col}24; color:{l_col};'>🚇 {route_short}</span>"
            desc = f"<strong>{f_name}</strong> → <strong>{t_name}</strong>"

        rows_html.append(
            f"<div class='route-leg-row'>"
            f"<div style='display:flex; align-items:center; gap:8px; flex-wrap:wrap;'>{badge}<span>{desc}</span></div>"
            f"<div style='font-weight:700; opacity:0.75; white-space:nowrap;'>{dur_m}m</div>"
            f"</div>"
        )

    st.markdown(f"<div class='route-preview-card'>{''.join(rows_html)}</div>", unsafe_allow_html=True)


def parse_itinerary_to_legs(itin):
    legs = []
    raw_legs = itin.get("legs", [])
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
        stop_code = from_obj.get("stopCode", "")
        to_stop_code = to_obj.get("stopCode", "")
        route_short = lg.get("routeShortName") or lg.get("route") or ""
        inter_stops = lg.get("intermediateStops", [])
        num_stops = len(inter_stops) + 1 if mode in ["BUS", "SUBWAY", "TRAM"] else 0

        stations = []
        entry_buf = 0
        exit_buf = 0
        if mode in ["SUBWAY", "TRAM"]:
            leg_start_ms = lg.get("startTime", 0)
            leg_end_ms = lg.get("endTime", 0)
            all_nodes = [{"name": from_name, "ts": leg_start_ms}]
            for s in inter_stops:
                all_nodes.append(
                    {"name": clean_stop_name(s.get("name", "Station")), "ts": s.get("arrival") or s.get("departure") or 0}
                )
            all_nodes.append({"name": to_name, "ts": leg_end_ms})

            total_hops = max(1, len(all_nodes) - 1)
            for idx_n, node in enumerate(all_nodes):
                if leg_end_ms > node["ts"] > 0:
                    rem_m = max(0, round((leg_end_ms - node["ts"]) / 60000))
                else:
                    rem_m = max(0, round(dur_min * ((total_hops - idx_n) / total_hops)))
                stations.append({"name": node["name"], "rem_min": rem_m})

            entry_buf = lookup_station_buffer(from_name, mode)
            exit_buf = lookup_station_buffer(to_name, mode)

        wait_min = 0
        if i > 0 and mode in ["BUS", "SUBWAY", "TRAM"]:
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
                "num_stops": num_stops,
                "stations": stations,
                "duration": dur_min,
                "wait": wait_min,
                "headway": 10 if mode == "BUS" else (5 if mode in ["SUBWAY", "TRAM"] else 0),
                "entry_buf": entry_buf,
                "exit_buf": exit_buf,
            }
        )
    return legs


# ---------------- SESSION STATE ----------------
if "depart_time" not in st.session_state:
    now_sgt = datetime.now(SGT)
    st.session_state.depart_time = time(now_sgt.hour, now_sgt.minute)
if "itineraries" not in st.session_state:
    st.session_state.itineraries = []
if "selected_itin_idx" not in st.session_state:
    st.session_state.selected_itin_idx = 0
if "active_legs" not in st.session_state:
    st.session_state.active_legs = []
if "calibration" not in st.session_state:
    st.session_state.calibration = None
if "auto_expand_buses" not in st.session_state:
    st.session_state.auto_expand_buses = False

# ---------------- HEADER ----------------
st.markdown(
    """
    <div class="app-header">
        <div class="app-title">🚇 SG Transit Estimator</div>
        <div class="app-sub">OneMap Routing • Live LTA Bus Timings • Full SG Station Buffers</div>
    </div>
    """,
    unsafe_allow_html=True,
)

token, auth_err = get_onemap_token()
if auth_err:
    st.error(auth_err)
    st.stop()

# ---------------- AUTO-RESTORE FROM URL QUERY PARAMS ----------------
qp = st.query_params
if not st.session_state.itineraries and not st.session_state.get("restored_from_url"):
    if "s" in qp and "e" in qp:
        st.session_state.restored_from_url = True
        try:
            saved_t = qp.get("t", "")
            if saved_t and ":" in saved_t:
                hh, mm = map(int, saved_t.split(":")[:2])
                st.session_state.depart_time = time(hh, mm)
            today_sgt = datetime.now(SGT).date()
            dep_dt = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
            itins = fetch_onemap_routes(qp["s"], qp["e"], dep_dt, token)
            if itins:
                r_idx = min(int(qp.get("r", "0")), len(itins) - 1)
                st.session_state.itineraries = itins
                st.session_state.selected_itin_idx = r_idx
                st.session_state.active_legs = parse_itinerary_to_legs(itins[r_idx])
        except Exception:
            pass

# ---------------- SEARCH CARD ----------------
with st.container(border=True):
    col_from, col_to = st.columns(2)
    with col_from:
        origin_query = st.text_input(
            "From",
            value=qp.get("fn", ""),
            placeholder="Start (e.g. Hillview MRT)",
        )
        origin_matches = search_onemap_places(origin_query, token) if origin_query else []
        origin_choice = None
        if origin_matches:
            origin_choice = st.selectbox(
                "Start match",
                origin_matches,
                format_func=lambda x: f"{clean_stop_name(x['SEARCHVAL'])} ({x['POSTAL']})"
                if x.get("POSTAL") != "NIL"
                else clean_stop_name(x["SEARCHVAL"]),
                label_visibility="collapsed",
            )

    with col_to:
        dest_query = st.text_input(
            "To",
            value=qp.get("tn", ""),
            placeholder="Destination (e.g. Stevens MRT)",
        )
        dest_matches = search_onemap_places(dest_query, token) if dest_query else []
        dest_choice = None
        if dest_matches:
            dest_choice = st.selectbox(
                "Dest match",
                dest_matches,
                format_func=lambda x: f"{clean_stop_name(x['SEARCHVAL'])} ({x['POSTAL']})"
                if x.get("POSTAL") != "NIL"
                else clean_stop_name(x["SEARCHVAL"]),
                label_visibility="collapsed",
            )

    t_col1, t_col2, t_col3 = st.columns([2, 1, 2])
    with t_col1:
        dep_t = st.time_input("Depart", value=st.session_state.depart_time, step=60, label_visibility="collapsed")
        st.session_state.depart_time = dep_t
    with t_col2:
        if st.button("Now", use_container_width=True):
            now_sgt = datetime.now(SGT)
            st.session_state.depart_time = time(now_sgt.hour, now_sgt.minute)
            st.rerun()
    with t_col3:
        fetch_clicked = st.button(
            "Find Routes",
            type="primary",
            disabled=not (origin_choice and dest_choice),
            use_container_width=True,
        )

if fetch_clicked and origin_choice and dest_choice:
    today_sgt = datetime.now(SGT).date()
    dep_dt = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
    start_ll = f"{origin_choice['LATITUDE']},{origin_choice['LONGITUDE']}"
    end_ll = f"{dest_choice['LATITUDE']},{dest_choice['LONGITUDE']}"
    with st.spinner("Finding routes..."):
        try:
            itins = fetch_onemap_routes(start_ll, end_ll, dep_dt, token)
            st.session_state.itineraries = itins
            st.session_state.selected_itin_idx = 0
            st.session_state.active_legs = parse_itinerary_to_legs(itins[0]) if itins else []
            st.session_state.calibration = None
            st.session_state.auto_expand_buses = False

            st.query_params["s"] = start_ll
            st.query_params["e"] = end_ll
            st.query_params["fn"] = origin_choice["SEARCHVAL"]
            st.query_params["tn"] = dest_choice["SEARCHVAL"]
            st.query_params["t"] = st.session_state.depart_time.strftime("%H:%M")
            st.query_params["r"] = "0"

            if not itins:
                st.warning("No public transport routes returned.")
        except Exception as e:
            st.error(f"Routing error: {e}")

# ---------------- CLEAN ROUTE SWITCHER + STRUCTURED PREVIEW CARD ----------------
if st.session_state.itineraries:
    pill_labels = []
    for idx, it in enumerate(st.session_state.itineraries):
        mins = round(it.get("duration", 0) / 60)
        transit_icons = " → ".join(
            f"{MODE_STYLE.get(l['mode'], MODE_STYLE['WALK'])['icon']}{l.get('routeShortName') or ''}"
            for l in it.get("legs", [])
            if l.get("mode", "").upper() != "WALK"
        )
        pill_labels.append(f"Option {idx + 1} · {mins}m ({transit_icons})")

    selected_pill = st.segmented_control(
        "Route Options",
        options=pill_labels,
        default=pill_labels[st.session_state.selected_itin_idx],
        label_visibility="collapsed",
        selection_mode="single",
    )
    if selected_pill is not None:
        chosen_idx = pill_labels.index(selected_pill)
        if chosen_idx != st.session_state.selected_itin_idx:
            st.session_state.selected_itin_idx = chosen_idx
            st.session_state.active_legs = parse_itinerary_to_legs(st.session_state.itineraries[chosen_idx])
            st.session_state.calibration = None
            st.session_state.auto_expand_buses = False
            st.query_params["r"] = str(chosen_idx)
            st.rerun()

    render_route_preview_card(st.session_state.itineraries[st.session_state.selected_itin_idx])

# ---------------- MID-JOURNEY MRT CALIBRATION & PACE CONTROLS ----------------
if st.session_state.active_legs:
    mrt_station_options = []
    for l_idx, lg in enumerate(st.session_state.active_legs):
        if lg["mode"] in ["SUBWAY", "TRAM"] and lg.get("stations"):
            for stn in lg["stations"]:
                mrt_station_options.append(
                    {
                        "leg_idx": l_idx,
                        "route": lg["route"],
                        "station_name": stn["name"],
                        "rem_min": stn["rem_min"],
                        "to_name": lg["to_name"],
                    }
                )

    ctrl_col1, ctrl_col2 = st.columns(2)
    with ctrl_col1:
        if mrt_station_options:
            with st.expander("📍 On the MRT? Calibrate", expanded=bool(st.session_state.calibration)):
                sel_stn = st.selectbox(
                    "Current station",
                    mrt_station_options,
                    format_func=lambda x: f"{x['route']} · {x['station_name']} ({x['rem_min']}m left)",
                    label_visibility="collapsed",
                )
                b_cal1, b_cal2 = st.columns([2, 1])
                if b_cal1.button("Sync Now", type="primary", use_container_width=True):
                    st.session_state.calibration = {
                        "leg_idx": sel_stn["leg_idx"],
                        "station_name": sel_stn["station_name"],
                        "rem_min": sel_stn["rem_min"],
                        "cal_dt": datetime.now(SGT),
                    }
                    fetch_lta_bus_arrivals.clear()
                    st.session_state.auto_expand_buses = True
                    st.rerun()
                if b_cal2.button("Reset", disabled=(st.session_state.calibration is None), use_container_width=True):
                    st.session_state.calibration = None
                    st.session_state.auto_expand_buses = False
                    st.rerun()
        else:
            st.caption("No MRT leg in this route")

    with ctrl_col2:
        with st.expander("⚙️ Pace & Station Buffers", expanded=False):
            walk_speed = st.slider(
                "Walk Speed (1.2x = faster)",
                min_value=0.70,
                max_value=1.50,
                value=1.10,
                step=0.05,
            )
            use_station_buffers = st.checkbox(
                "Include MRT Entry/Exit Buffers",
                value=True,
                help="Adds structural entrance-to-platform walking minutes for all SG MRT stations.",
            )
            extra_buffer = st.number_input("Extra Safety Buffer (m)", 0, 30, 0, 1)

    # ---------------- TIMELINE COMPUTATION ----------------
    cal = st.session_state.calibration
    today_sgt = datetime.now(SGT).date()
    if cal:
        cursor = cal["cal_dt"]
        start_leg_idx = cal["leg_idx"]
        st.info(f"📍 Synced at **{cal['station_name']}** ({cal['cal_dt'].strftime('%H:%M')}) — live bus ETAs refreshed.")
    else:
        cursor = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
        start_leg_idx = 0

    leave_dt = cursor
    total_move = 0
    total_wait = 0
    worst_extra = 0
    timeline_blocks = []

    active_list = st.session_state.active_legs
    for leg_idx in range(start_leg_idx, len(active_list)):
        leg = active_list[leg_idx]
        prev_leg = active_list[leg_idx - 1] if leg_idx > start_leg_idx else None
        next_leg = active_list[leg_idx + 1] if leg_idx + 1 < len(active_list) else None

        style = MODE_STYLE.get(leg["mode"], MODE_STYLE["WALK"])
        badge_color = get_line_color(leg["route"], style["color"]) if leg["mode"] in ["SUBWAY", "TRAM"] else style["color"]
        is_cal_leg = bool(cal and leg_idx == cal["leg_idx"])

        # 1. MRT Station Entry or Interchange Transfer Buffer (before train)
        if use_station_buffers and not is_cal_leg and leg["mode"] in ["SUBWAY", "TRAM"]:
            stn_key = leg["from_name"].lower()
            is_interchange = prev_leg is not None and prev_leg["mode"] in ["SUBWAY", "TRAM"]
            if is_interchange:
                ic_min = STATION_INTERCHANGE_BUFFERS.get(stn_key, 3)
                if ic_min > 0:
                    ic_end = cursor + timedelta(minutes=ic_min)
                    timeline_blocks.append(
                        {
                            "type": "station_buf",
                            "start": cursor,
                            "end": ic_end,
                            "duration": ic_min,
                            "badge": "🔄 Transfer",
                            "color": "#8E44AD",
                            "title": f"Interchange Walk at {leg['from_name']}",
                            "sub": "Platform-to-platform estimate",
                        }
                    )
                    cursor = ic_end
                    total_move += ic_min
            else:
                ent_min = leg.get("entry_buf", 0)
                if ent_min > 0:
                    ent_end = cursor + timedelta(minutes=ent_min)
                    timeline_blocks.append(
                        {
                            "type": "station_buf",
                            "start": cursor,
                            "end": ent_end,
                            "duration": ent_min,
                            "badge": "🔽 Station Entry",
                            "color": "#5D6D7E",
                            "title": f"Enter {leg['from_name']} to Platform",
                            "sub": "Station depth estimate",
                        }
                    )
                    cursor = ent_end
                    total_move += ent_min

        # 2. Main Leg (plus Wait before transit)
        if is_cal_leg:
            move_m = cal["rem_min"]
            wait_m = 0
            title_txt = f"{cal['station_name']} → {leg['to_name']}"
            sub_txt = "Calibrated remaining ride"
        else:
            move_m = max(1, round(leg["duration"] / walk_speed)) if leg["mode"] == "WALK" else leg["duration"]
            wait_m = leg.get("wait", 0)
            title_txt = leg["title"]
            sub_txt = leg.get("subtitle", "")

        headway_m = leg.get("headway", 0)
        reach_stop_dt = cursor

        if wait_m > 0:
            w_end = cursor + timedelta(minutes=wait_m)
            timeline_blocks.append(
                {
                    "type": "wait",
                    "start": cursor,
                    "end": w_end,
                    "duration": wait_m,
                    "badge": "⏱️ Wait",
                    "color": "#95A5A6",
                    "title": f"Wait for {leg['route'] or style['name']}",
                    "sub": "",
                }
            )
            cursor = w_end
            total_wait += wait_m

        m_end = cursor + timedelta(minutes=move_m)
        badge_label = f"{style['icon']} {leg['route']}" if leg["route"] else f"{style['icon']} {style['name']}"
        timeline_blocks.append(
            {
                "type": "leg",
                "leg_idx": leg_idx,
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

        # 3. MRT Station Exit Buffer (only if NOT transferring directly to another MRT)
        if use_station_buffers and leg["mode"] in ["SUBWAY", "TRAM"]:
            next_is_mrt = next_leg is not None and next_leg["mode"] in ["SUBWAY", "TRAM"]
            if not next_is_mrt:
                ext_min = leg.get("exit_buf", 0)
                if ext_min > 0:
                    ext_end = cursor + timedelta(minutes=ext_min)
                    timeline_blocks.append(
                        {
                            "type": "station_buf",
                            "start": cursor,
                            "end": ext_end,
                            "duration": ext_min,
                            "badge": "🔼 Station Exit",
                            "color": "#5D6D7E",
                            "title": f"Exit {leg['to_name']} to Street",
                            "sub": "Station depth estimate",
                        }
                    )
                    cursor = ext_end
                    total_move += ext_min

    if extra_buffer > 0:
        b_end = cursor + timedelta(minutes=extra_buffer)
        timeline_blocks.append(
            {
                "type": "buffer",
                "start": cursor,
                "end": b_end,
                "duration": extra_buffer,
                "badge": "🛡️ Buffer",
                "color": "#7F8C8D",
                "title": "Personal Safety Buffer",
                "sub": "",
            }
        )
        cursor = b_end
        total_wait += extra_buffer

    total_mins = total_move + total_wait
    arrive_real = cursor
    arrive_best = leave_dt + timedelta(minutes=total_move + extra_buffer)
    arrive_worst = arrive_real + timedelta(minutes=worst_extra)

    # ---------------- HERO KPI STRIP ----------------
    start_lbl = "Synced Now" if cal else "Leave"
    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-box">
                <div class="kpi-label">{start_lbl}</div>
                <div class="kpi-val">{leave_dt.strftime('%H:%M')}</div>
                <div class="kpi-delta">SGT</div>
            </div>
            <div class="kpi-box kpi-box-primary">
                <div class="kpi-label">🎯 Realistic</div>
                <div class="kpi-val">{arrive_real.strftime('%H:%M')}</div>
                <div class="kpi-delta">{total_mins} min total</div>
            </div>
            <div class="kpi-box">
                <div class="kpi-label">😬 If Missed</div>
                <div class="kpi-val">{arrive_worst.strftime('%H:%M')}</div>
                <div class="kpi-delta">+{worst_extra} min</div>
            </div>
        </div>
        <div class="meta-strip">
            <span>⚡ <strong>Best Case:</strong> {arrive_best.strftime('%H:%M')} ({total_move + extra_buffer}m)</span>
            <span>🚶/🚇 <strong>Move:</strong> {total_move}m · ⏱️ <strong>Wait:</strong> {total_wait}m</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---------------- STEP-BY-STEP TIMELINE CARDS ----------------
    for blk in timeline_blocks:
        sub_txt = f" · {blk['sub']}" if blk["sub"] else ""
        st.markdown(
            f"""
            <div class="leg-card" style="border-left-color: {blk['color']};">
                <div class="leg-top">
                    <div>
                        <span class="pill" style="background:{blk['color']}22; color:{blk['color']}; margin-bottom:4px;">
                            {blk['badge']}
                        </span>
                        <div class="leg-title">{blk['title']}</div>
                        <div class="leg-sub">{blk['start'].strftime('%H:%M')} → {blk['end'].strftime('%H:%M')}{sub_txt}</div>
                    </div>
                    <div class="leg-dur">{blk['duration']}m</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Clickable Live Bus Timings under every Bus leg
        if blk["type"] == "leg" and blk["mode"] == "BUS" and blk["stop_code"]:
            reach_str = blk["reach_stop_dt"].strftime("%H:%M")
            with st.expander(
                f"📡 Live Bus {blk['route']} @ {blk['stop_code']} (Reach at {reach_str})",
                expanded=st.session_state.auto_expand_buses,
            ):
                arrivals, err = fetch_lta_bus_arrivals(blk["stop_code"], blk["route"])
                if err:
                    st.warning(err)
                elif not arrivals:
                    st.info("No active live buses reported right now.")
                else:
                    window, all_before = select_chronological_bus_window(arrivals, blk["reach_stop_dt"])
                    if all_before:
                        st.caption(f"ℹ️ Live LTA buses arrive before **{reach_str}** — projecting upcoming buses from live headway.")

                    cols = st.columns(len(window))
                    for w_i, item in enumerate(window):
                        b = item["bus"]
                        diff_min = round((b["eta_dt"] - blk["reach_stop_dt"]).total_seconds() / 60)
                        if diff_min < 0:
                            rel_txt = f"{abs(diff_min)}m early"
                        elif diff_min == 0:
                            rel_txt = "On arrival"
                        else:
                            rel_txt = f"{diff_min}m wait"

                        load_txt = LOAD_LABELS.get(b["load"], "")
                        slot_cls = "bus-slot bus-slot-likely" if item["is_likely"] else "bus-slot"

                        with cols[w_i]:
                            st.markdown(
                                f"""
                                <div class="{slot_cls}">
                                    <div style="font-size:0.74rem; font-weight:700; opacity:0.8;">{item['role']}</div>
                                    <div style="font-size:1.3rem; font-weight:800; margin:3px 0;">
                                        {b['eta_dt'].strftime('%H:%M')}
                                    </div>
                                    <div style="font-size:0.8rem; font-weight:600;">{rel_txt}</div>
                                    <div style="font-size:0.72rem; opacity:0.72; margin-top:3px;">
                                        {load_txt} · {b['type']}
                                    </div>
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
                                st.rerun()

                    if st.button("🔄 Refresh Bus ETAs", key=f"ref_bus_{blk['leg_idx']}"):
                        fetch_lta_bus_arrivals.clear()
                        st.rerun()

    # Optional Fine-Tuning
    with st.expander("✏️ Fine-Tune Individual Legs", expanded=False):
        for idx, leg in enumerate(st.session_state.active_legs):
            st.markdown(f"**{idx + 1}. {leg['title']}**")
            ec1, ec2, ec3 = st.columns(3)
            leg["duration"] = ec1.number_input("Travel (m)", 1, 180, int(leg["duration"]), key=f"ed_d_{idx}")
            if leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
                leg["wait"] = ec2.number_input("Wait (m)", 0, 60, int(leg["wait"]), key=f"ed_w_{idx}")
                leg["headway"] = ec3.number_input("Headway (m)", 0, 60, int(leg["headway"]), key=f"ed_h_{idx}")
            if leg["mode"] in ["SUBWAY", "TRAM"]:
                sc1, sc2 = st.columns(2)
                leg["entry_buf"] = sc1.number_input("Entry Buf (m)", 0, 15, int(leg.get("entry_buf", 0)), key=f"ed_en_{idx}")
                leg["exit_buf"] = sc2.number_input("Exit Buf (m)", 0, 15, int(leg.get("exit_buf", 0)), key=f"ed_ex_{idx}")

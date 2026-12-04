import time as pytime
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
import requests
import streamlit as st

SGT = ZoneInfo("Asia/Singapore")

st.set_page_config(
    page_title="SG Live Transit Estimator",
    page_icon="🚇",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.1rem; padding-bottom: 3rem; max-width: 700px; }
    .leg-card {
        border-left: 4px solid #4A90E2;
        background: rgba(128, 128, 128, 0.08);
        padding: 10px 14px;
        border-radius: 0 10px 10px 0;
        margin-bottom: 8px;
    }
    .badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 6px;
    }
    .bus-slot {
        border: 1px solid rgba(128, 128, 128, 0.25);
        border-radius: 10px;
        padding: 10px;
        text-align: center;
        margin-bottom: 6px;
    }
    .bus-slot-likely {
        border: 2px solid #F39C12;
        background: rgba(243, 156, 18, 0.10);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

MODE_STYLE = {
    "WALK": {"icon": "🚶", "color": "#2ECC71", "name": "Walk"},
    "BUS": {"icon": "🚌", "color": "#F39C12", "name": "Bus"},
    "SUBWAY": {"icon": "🚇", "color": "#3498DB", "name": "MRT / LRT"},
    "TRAM": {"icon": "🚊", "color": "#9B59B6", "name": "LRT"},
}

LOAD_LABELS = {"SEA": "🟢 Seats", "SDA": "🟡 Standing", "LSD": "🔴 Limited"}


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

    likely_idx = next((i for i, b in enumerate(arrivals) if b["eta_dt"] >= reach_stop_dt), None)
    if likely_idx is None:
        return [
            {"role": "Earlier (Before Arrival)", "is_likely": False, "bus": b}
            for b in arrivals
        ], True

    window = []
    if likely_idx > 0:
        window.append({"role": "⏪ Earlier (Hurry)", "is_likely": False, "bus": arrivals[likely_idx - 1]})
    window.append({"role": "🎯 Most Likely", "is_likely": True, "bus": arrivals[likely_idx]})
    if likely_idx + 1 < len(arrivals):
        window.append({"role": "⏩ Next (If Missed)", "is_likely": False, "bus": arrivals[likely_idx + 1]})
    return window, False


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
        to_obj =

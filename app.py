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


def fetch_lta_bus_arrivals(stop_code, service_no):
    lta_key = st.secrets.get("LTA_ACCOUNT_KEY", "")
    if not lta_key or not stop_code:
        return None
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
            return []
        now_sgt = datetime.now(SGT)
        arrivals = []
        for slot in ["NextBus", "NextBus2", "NextBus3"]:
            bus = services[0].get(slot, {})
            eta_str = bus.get("EstimatedArrival", "")
            if eta_str:
                eta_dt = datetime.fromisoformat(eta_str)
                mins = max(0, round((eta_dt - now_sgt).total_seconds() / 60))
                arrivals.append(
                    {
                        "mins": mins,
                        "eta_dt": eta_dt,
                        "load": bus.get("Load", ""),
                        "type": bus.get("Type", ""),
                    }
                )
        return arrivals
    except Exception:
        return None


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
        from_name = from_obj.get("name", "Origin")
        to_name = to_obj.get("name", "Destination")
        stop_code = from_obj.get("stopCode", "")
        route_short = lg.get("routeShortName") or lg.get("route") or ""
        num_stops = len(lg.get("intermediateStops", [])) + 1 if mode in ["BUS", "SUBWAY", "TRAM"] else 0

        # Estimate initial scheduled wait before this transit leg from API timestamps
        wait_min = 0
        if i > 0 and mode in ["BUS", "SUBWAY", "TRAM"]:
            prev_end_ms = raw_legs[i - 1].get("endTime", 0)
            curr_start_ms = lg.get("startTime", 0)
            if curr_start_ms > prev_end_ms > 0:
                wait_min = max(0, round((curr_start_ms - prev_end_ms) / 60000))

        if mode == "WALK":
            title = f"Walk to {to_name} ({dist_m}m)"
        elif mode == "BUS":
            title = f"Bus {route_short}: {from_name} ({stop_code}) → {to_name}"
        else:
            title = f"{route_short} MRT: {from_name} → {to_name}"

        legs.append(
            {
                "mode": mode,
                "title": title,
                "route": route_short,
                "from_name": from_name,
                "to_name": to_name,
                "stop_code": stop_code,
                "num_stops": num_stops,
                "duration": dur_min,
                "wait": wait_min,
                "headway": 10 if mode == "BUS" else (5 if mode in ["SUBWAY", "TRAM"] else 0),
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

# ---------------- UI: ORIGIN & DESTINATION ----------------
st.title("🚇 SG Live Transit Estimator")

token, auth_err = get_onemap_token()
if auth_err:
    st.error(auth_err)
    st.info(
        "Register free at **onemap.gov.sg/apidocs/register**, then add `ONEMAP_EMAIL` and "
        "`ONEMAP_PASSWORD` in Streamlit Cloud → Settings → Secrets."
    )
    st.stop()

col_from, col_to = st.columns(2)
with col_from:
    origin_query = st.text_input("📍 From (Place / Postal / MRT)", placeholder="e.g. Beauty World MRT")
    origin_matches = search_onemap_places(origin_query, token) if origin_query else []
    origin_choice = None
    if origin_matches:
        origin_choice = st.selectbox(
            "Select Start",
            origin_matches,
            format_func=lambda x: f"{x['SEARCHVAL']} ({x['POSTAL']})" if x.get("POSTAL") != "NIL" else x["SEARCHVAL"],
            label_visibility="collapsed",
        )

with col_to:
    dest_query = st.text_input("🏁 To (Place / Postal / MRT)", placeholder="e.g. Dhoby Ghaut MRT")
    dest_matches = search_onemap_places(dest_query, token) if dest_query else []
    dest_choice = None
    if dest_matches:
        dest_choice = st.selectbox(
            "Select Destination",
            dest_matches,
            format_func=lambda x: f"{x['SEARCHVAL']} ({x['POSTAL']})" if x.get("POSTAL") != "NIL" else x["SEARCHVAL"],
            label_visibility="collapsed",
        )

t_col1, t_col2, t_col3 = st.columns([2, 1, 2])
with t_col1:
    dep_t = st.time_input("Leave At", value=st.session_state.depart_time, step=60, label_visibility="collapsed")
    st.session_state.depart_time = dep_t
with t_col2:
    if st.button("Now", use_container_width=True):
        now_sgt = datetime.now(SGT)
        st.session_state.depart_time = time(now_sgt.hour, now_sgt.minute)
        st.rerun()
with t_col3:
    fetch_clicked = st.button(
        "🔍 Fetch Routes",
        type="primary",
        disabled=not (origin_choice and dest_choice),
        use_container_width=True,
    )

if fetch_clicked and origin_choice and dest_choice:
    today_sgt = datetime.now(SGT).date()
    dep_dt = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
    start_ll = f"{origin_choice['LATITUDE']},{origin_choice['LONGITUDE']}"
    end_ll = f"{dest_choice['LATITUDE']},{dest_choice['LONGITUDE']}"
    with st.spinner("Querying OneMap Public Transport Routing..."):
        try:
            itins = fetch_onemap_routes(start_ll, end_ll, dep_dt, token)
            st.session_state.itineraries = itins
            st.session_state.selected_itin_idx = 0
            st.session_state.active_legs = parse_itinerary_to_legs(itins[0]) if itins else []
            if not itins:
                st.warning("No public transport routes returned for those points/time.")
        except Exception as e:
            st.error(f"Routing error: {e}")

# ---------------- ROUTE OPTION SELECTOR ----------------
if st.session_state.itineraries:
    st.divider()
    option_labels = []
    for idx, it in enumerate(st.session_state.itineraries):
        mins = round(it.get("duration", 0) / 60)
        modes = " → ".join(
            f"{MODE_STYLE.get(l['mode'], MODE_STYLE['WALK'])['icon']}{l.get('routeShortName') or ''}"
            for l in it.get("legs", [])
        )
        option_labels.append(f"Route {idx + 1} ({mins} min): {modes}")

    chosen_idx = st.radio(
        "OneMap Route Options",
        range(len(option_labels)),
        index=st.session_state.selected_itin_idx,
        format_func=lambda i: option_labels[i],
    )
    if chosen_idx != st.session_state.selected_itin_idx:
        st.session_state.selected_itin_idx = chosen_idx
        st.session_state.active_legs = parse_itinerary_to_legs(st.session_state.itineraries[chosen_idx])
        st.rerun()

# ---------------- PERSONAL PACE OVERRIDES & TIMELINE ----------------
if st.session_state.active_legs:
    with st.expander("⚙️ Personal Pace & Transfer Adjustments", expanded=False):
        c1, c2 = st.columns(2)
        walk_mult = c1.slider("Your Walk Speed Multiplier", 0.65, 1.35, 0.90, 0.05)
        extra_buffer = c2.number_input("Extra Safety Buffer (min)", 0, 30, 0, 1)

    # Check if the first transit leg is a Bus and pull live LTA DataMall ETAs
    first_bus_idx = next((i for i, l in enumerate(st.session_state.active_legs) if l["mode"] == "BUS" and l["stop_code"]), None)
    if first_bus_idx is not None:
        bus_leg = st.session_state.active_legs[first_bus_idx]
        arrivals = fetch_lta_bus_arrivals(bus_leg["stop_code"], bus_leg["route"])
        if arrivals:
            walk_before_min = sum(
                max(1, round(l["duration"] * walk_mult))
                for l in st.session_state.active_legs[:first_bus_idx]
                if l["mode"] == "WALK"
            )
            st.info(
                f"📡 **Live LTA Bus {bus_leg['route']} at Stop {bus_leg['stop_code']}** "
                f"(you reach stop in ~{walk_before_min}m):"
            )
            b_cols = st.columns(len(arrivals))
            load_emoji = {"SEA": "🟢", "SDA": "🟡", "LSD": "🔴"}
            for b_i, arr in enumerate(arrivals):
                implied_wait = max(0, arr["mins"] - walk_before_min)
                catchable = "✅" if arr["mins"] >= walk_before_min else "⚠️ Tight"
                btn_label = f"Bus {b_i + 1}: {arr['mins']}m {load_emoji.get(arr['load'], '')} ({catchable})"
                if b_cols[b_i].button(btn_label, key=f"lta_pick_{b_i}", use_container_width=True):
                    st.session_state.active_legs[first_bus_idx]["wait"] = implied_wait
                    st.rerun()

    # Compute exact chained timestamps
    today_sgt = datetime.now(SGT).date()
    cursor = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
    leave_dt = cursor
    total_move = 0
    total_wait = 0
    worst_extra = 0
    timeline_blocks = []

    for leg in st.session_state.active_legs:
        style = MODE_STYLE.get(leg["mode"], MODE_STYLE["WALK"])
        move_m = max(1, round(leg["duration"] * walk_mult)) if leg["mode"] == "WALK" else leg["duration"]
        wait_m = leg.get("wait", 0)
        headway_m = leg.get("headway", 0)

        if wait_m > 0:
            w_end = cursor + timedelta(minutes=wait_m)
            timeline_blocks.append(
                {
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
        stops_txt = f"{leg['num_stops']} stops" if leg["num_stops"] > 0 else ""
        timeline_blocks.append(
            {
                "start": cursor,
                "end": m_end,
                "duration": move_m,
                "badge": f"{style['icon']} {style['name']}",
                "color": style["color"],
                "title": leg["title"],
                "sub": stops_txt,
            }
        )
        cursor = m_end
        total_move += move_m
        if leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
            worst_extra += max(0, headway_m - wait_m)

    if extra_buffer > 0:
        b_end = cursor + timedelta(minutes=extra_buffer)
        timeline_blocks.append(
            {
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

    # Top Metrics
    m1, m2, m3 = st.columns(3)
    m1.metric("🚪 Leave", leave_dt.strftime("%H:%M"))
    m2.metric("🎯 Realistic Arrival", arrive_real.strftime("%H:%M"), f"{total_mins} min")
    m3.metric("😬 If Missed", arrive_worst.strftime("%H:%M"), f"+{worst_extra} min", delta_color="inverse")
    st.caption(
        f"⚡ **Zero-Wait Best Case:** {arrive_best.strftime('%H:%M')} ({total_move + extra_buffer} min)  •  "
        f"**Moving:** {total_move}m  •  **Waiting:** {total_wait}m"
    )

    # Step-by-Step Timeline Cards
    for blk in timeline_blocks:
        sub_html = f" • {blk['sub']}" if blk["sub"] else ""
        st.markdown(
            f"""
            <div class="leg-card" style="border-left-color: {blk['color']};">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <span class="badge" style="background:{blk['color']}22; color:{blk['color']};">
                            {blk['badge']}
                        </span>
                        <strong>{blk['title']}</strong>
                    </div>
                    <div style="font-weight:700; white-space:nowrap;">{blk['duration']} min</div>
                </div>
                <div style="font-size:0.84rem; opacity:0.8; margin-top:4px;">
                    {blk['start'].strftime('%H:%M')} → {blk['end'].strftime('%H:%M')}{sub_html}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Optional Fine-Tuning of Individual Fetched Legs
    with st.expander("✏️ Override Individual Leg Durations / Waits", expanded=False):
        for idx, leg in enumerate(st.session_state.active_legs):
            st.markdown(f"**{idx + 1}. {leg['title']}**")
            ec1, ec2, ec3 = st.columns(3)
            leg["duration"] = ec1.number_input("Travel (m)", 1, 180, int(leg["duration"]), key=f"ed_d_{idx}")
            if leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
                leg["wait"] = ec2.number_input("Wait (m)", 0, 60, int(leg["wait"]), key=f"ed_w_{idx}")
                leg["headway"] = ec3.number_input("Headway (m)", 0, 60, int(leg["headway"]), key=f"ed_h_{idx}")

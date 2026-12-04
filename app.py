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


def format_itinerary_option(idx, itin):
    mins = round(itin.get("duration", 0) / 60)
    parts = []
    for lg in itin.get("legs", []):
        mode = lg.get("mode", "WALK").upper()
        if mode not in MODE_STYLE:
            mode = "SUBWAY" if "RAIL" in mode else "WALK"

        from_obj = lg.get("from", {})
        to_obj = lg.get("to", {})
        from_name = from_obj.get("name", "Origin")
        to_name = to_obj.get("name", "Destination")
        from_code = from_obj.get("stopCode", "")
        to_code = to_obj.get("stopCode", "")
        route_short = lg.get("routeShortName") or lg.get("route") or ""

        if mode == "WALK":
            w_min = max(1, round(lg.get("duration", 60) / 60))
            parts.append(f"🚶 {w_min}m")
        elif mode == "BUS":
            f_txt = f"{from_name} ({from_code})" if from_code else from_name
            t_txt = f"{to_name} ({to_code})" if to_code else to_name
            parts.append(f"🚌 Bus {route_short}: {f_txt} → {t_txt}")
        else:
            parts.append(f"🚇 {route_short} MRT: {from_name} → {to_name}")

    summary = "  |  ".join(parts)
    return f"Route {idx + 1} ({mins} min) — {summary}"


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
        to_stop_code = to_obj.get("stopCode", "")
        route_short = lg.get("routeShortName") or lg.get("route") or ""
        inter_stops = lg.get("intermediateStops", [])
        num_stops = len(inter_stops) + 1 if mode in ["BUS", "SUBWAY", "TRAM"] else 0

        stations = []
        if mode in ["SUBWAY", "TRAM"]:
            leg_start_ms = lg.get("startTime", 0)
            leg_end_ms = lg.get("endTime", 0)
            all_nodes = [{"name": from_name, "ts": leg_start_ms}]
            for s in inter_stops:
                all_nodes.append({"name": s.get("name", "Station"), "ts": s.get("arrival") or s.get("departure") or 0})
            all_nodes.append({"name": to_name, "ts": leg_end_ms})

            total_hops = max(1, len(all_nodes) - 1)
            for idx_n, node in enumerate(all_nodes):
                if leg_end_ms > node["ts"] > 0:
                    rem_m = max(0, round((leg_end_ms - node["ts"]) / 60000))
                else:
                    rem_m = max(0, round(dur_min * ((total_hops - idx_n) / total_hops)))
                stations.append({"name": node["name"], "rem_min": rem_m})

        wait_min = 0
        if i > 0 and mode in ["BUS", "SUBWAY", "TRAM"]:
            prev_end_ms = raw_legs[i - 1].get("endTime", 0)
            curr_start_ms = lg.get("startTime", 0)
            if curr_start_ms > prev_end_ms > 0:
                wait_min = max(0, round((curr_start_ms - prev_end_ms) / 60000))

        if mode == "WALK":
            title = f"Walk to {to_name} ({dist_m}m)"
        elif mode == "BUS":
            f_txt = f"{from_name} ({stop_code})" if stop_code else from_name
            t_txt = f"{to_name} ({to_stop_code})" if to_stop_code else to_name
            title = f"Bus {route_short}: {f_txt} → {t_txt}"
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
                "stations": stations,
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
if "calibration" not in st.session_state:
    st.session_state.calibration = None
if "auto_expand_buses" not in st.session_state:
    st.session_state.auto_expand_buses = False

# ---------------- UI HEADER & AUTH ----------------
st.title("🚇 SG Live Transit Estimator")

token, auth_err = get_onemap_token()
if auth_err:
    st.error(auth_err)
    st.info(
        "Register free at **onemap.gov.sg/apidocs/register**, then add `ONEMAP_EMAIL` and "
        "`ONEMAP_PASSWORD` in Streamlit Cloud → Settings → Secrets."
    )
    st.stop()

# ---------------- AUTO-RESTORE FROM URL QUERY PARAMS AFTER REFRESH ----------------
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
                st.toast("🔄 Restored your last route automatically after refresh.")
        except Exception:
            pass

# ---------------- ORIGIN & DESTINATION INPUTS ----------------
col_from, col_to = st.columns(2)
with col_from:
    origin_query = st.text_input(
        "📍 From (Place / Postal / MRT)",
        value=qp.get("fn", ""),
        placeholder="e.g. Beauty World MRT",
    )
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
    dest_query = st.text_input(
        "🏁 To (Place / Postal / MRT)",
        value=qp.get("tn", ""),
        placeholder="e.g. Dhoby Ghaut MRT",
    )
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
            st.session_state.calibration = None
            st.session_state.auto_expand_buses = False

            st.query_params["s"] = start_ll
            st.query_params["e"] = end_ll
            st.query_params["fn"] = origin_choice["SEARCHVAL"]
            st.query_params["tn"] = dest_choice["SEARCHVAL"]
            st.query_params["t"] = st.session_state.depart_time.strftime("%H:%M")
            st.query_params["r"] = "0"

            if not itins:
                st.warning("No public transport routes returned for those points/time.")
        except Exception as e:
            st.error(f"Routing error: {e}")

# ---------------- ROUTE OPTION SELECTOR ----------------
if st.session_state.itineraries:
    st.divider()
    option_labels = [
        format_itinerary_option(idx, it)
        for idx, it in enumerate(st.session_state.itineraries)
    ]

    chosen_idx = st.radio(
        "OneMap Route Options",
        range(len(option_labels)),
        index=st.session_state.selected_itin_idx,
        format_func=lambda i: option_labels[i],
    )
    if chosen_idx != st.session_state.selected_itin_idx:
        st.session_state.selected_itin_idx = chosen_idx
        st.session_state.active_legs = parse_itinerary_to_legs(st.session_state.itineraries[chosen_idx])
        st.session_state.calibration = None
        st.session_state.auto_expand_buses = False
        st.query_params["r"] = str(chosen_idx)
        st.rerun()

# ---------------- MID-JOURNEY MRT CALIBRATION PANEL ----------------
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

    if mrt_station_options:
        with st.expander("📍 On the MRT? Calibrate Position & Refresh Upcoming Buses", expanded=bool(st.session_state.calibration)):
            sel_stn = st.selectbox(
                "Select the MRT station you are at right now:",
                mrt_station_options,
                format_func=lambda x: f"{x['route']} — {x['station_name']} ({x['rem_min']}m left to {x['to_name']})",
            )
            cal_c1, cal_c2 = st.columns([2, 1])
            if cal_c1.button("📍 Calibrate to Now & Refresh Buses", type="primary", use_container_width=True):
                st.session_state.calibration = {
                    "leg_idx": sel_stn["leg_idx"],
                    "station_name": sel_stn["station_name"],
                    "rem_min": sel_stn["rem_min"],
                    "cal_dt": datetime.now(SGT),
                }
                fetch_lta_bus_arrivals.clear()
                st.session_state.auto_expand_buses = True
                st.rerun()
            if cal_c2.button("Reset", disabled=(st.session_state.calibration is None), use_container_width=True):
                st.session_state.calibration = None
                st.session_state.auto_expand_buses = False
                st.rerun()

    # ---------------- PERSONAL PACE & TIMELINE CALCULATION ----------------
    with st.expander("⚙️ Personal Pace & Transfer Adjustments", expanded=False):
        c1, c2 = st.columns(2)
        walk_mult = c1.slider("Your Walk Speed Multiplier", 0.65, 1.35, 0.90, 0.05)
        extra_buffer = c2.number_input("Extra Safety Buffer (min)", 0, 30, 0, 1)

    cal = st.session_state.calibration
    today_sgt = datetime.now(SGT).date()
    if cal:
        cursor = cal["cal_dt"]
        start_leg_idx = cal["leg_idx"]
        st.success(
            f"📍 **Calibrated at {cal['station_name']}** as of **{cal['cal_dt'].strftime('%H:%M')}** — "
            f"upcoming bus timings refreshed."
        )
    else:
        cursor = datetime.combine(today_sgt, st.session_state.depart_time, tzinfo=SGT)
        start_leg_idx = 0

    leave_dt = cursor
    total_move = 0
    total_wait = 0
    worst_extra = 0
    timeline_blocks = []

    for leg_idx in range(start_leg_idx, len(st.session_state.active_legs)):
        leg = st.session_state.active_legs[leg_idx]
        style = MODE_STYLE.get(leg["mode"], MODE_STYLE["WALK"])

        is_cal_leg = bool(cal and leg_idx == cal["leg_idx"])
        if is_cal_leg:
            move_m = cal["rem_min"]
            wait_m = 0
            title_txt = f"{leg['route']} MRT (Calibrated): {cal['station_name']} → {leg['to_name']}"
        else:
            move_m = max(1, round(leg["duration"] * walk_mult)) if leg["mode"] == "WALK" else leg["duration"]
            wait_m = leg.get("wait", 0)
            title_txt = leg["title"]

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
        stops_txt = "" if is_cal_leg else (f"{leg['num_stops']} stops" if leg["num_stops"] > 0 else "")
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
                "badge": f"{style['icon']} {style['name']}",
                "color": style["color"],
                "title": title_txt,
                "sub": stops_txt,
            }
        )
        cursor = m_end
        total_move += move_m
        if not is_cal_leg and leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
            worst_extra += max(0, headway_m - wait_m)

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

    # Top Metrics
    m1, m2, m3 = st.columns(3)
    m1.metric("📍 Start / Now" if cal else "🚪 Leave", leave_dt.strftime("%H:%M"))
    m2.metric("🎯 Realistic Arrival", arrive_real.strftime("%H:%M"), f"{total_mins} min")
    m3.metric("😬 If Missed", arrive_worst.strftime("%H:%M"), f"+{worst_extra} min", delta_color="inverse")
    st.caption(
        f"⚡ **Zero-Wait Best Case:** {arrive_best.strftime('%H:%M')} ({total_move + extra_buffer} min)  •  "
        f"**Moving:** {total_move}m  •  **Waiting:** {total_wait}m"
    )

    # Step-by-Step Timeline Cards + Live Bus Expanders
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

        if blk["type"] == "leg" and blk["mode"] == "BUS" and blk["stop_code"]:
            reach_str = blk["reach_stop_dt"].strftime("%H:%M")
            with st.expander(
                f"📡 Live Bus {blk['route']} Timings @ Stop {blk['stop_code']} (You reach at {reach_str})",
                expanded=st.session_state.auto_expand_buses,
            ):
                arrivals, err = fetch_lta_bus_arrivals(blk["stop_code"], blk["route"])
                if err:
                    st.warning(err)
                elif not arrivals:
                    st.info("No active live buses reported by LTA for this service right now.")
                else:
                    window, all_before = select_chronological_bus_window(arrivals, blk["reach_stop_dt"])
                    if all_before:
                        st.caption(
                            f"⚠️ All 3 current live buses arrive before you reach the stop at **{reach_str}**. "
                            f"Showing current live arrivals for reference:"
                        )

                    cols = st.columns(len(window))
                    for w_i, item in enumerate(window):
                        b = item["bus"]
                        diff_min = round((b["eta_dt"] - blk["reach_stop_dt"]).total_seconds() / 60)
                        if diff_min < 0:
                            rel_txt = f"{abs(diff_min)}m before you reach"
                        elif diff_min == 0:
                            rel_txt = "Right as you reach"
                        else:
                            rel_txt = f"{diff_min}m wait"

                        load_txt = LOAD_LABELS.get(b["load"], "")
                        slot_cls = "bus-slot bus-slot-likely" if item["is_likely"] else "bus-slot"

                        with cols[w_i]:
                            st.markdown(
                                f"""
                                <div class="{slot_cls}">
                                    <div style="font-size:0.78rem; font-weight:700; opacity:0.85;">{item['role']}</div>
                                    <div style="font-size:1.35rem; font-weight:800; margin:4px 0;">
                                        {b['eta_dt'].strftime('%H:%M')}
                                    </div>
                                    <div style="font-size:0.82rem; font-weight:600;">{rel_txt}</div>
                                    <div style="font-size:0.75rem; opacity:0.75; margin-top:4px;">
                                        {load_txt} • {b['type']}
                                    </div>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                            if st.button(
                                "Use This Bus",
                                key=f"pick_bus_{blk['leg_idx']}_{w_i}",
                                use_container_width=True,
                            ):
                                st.session_state.active_legs[blk["leg_idx"]]["wait"] = max(0, diff_min)
                                st.rerun()

                    if st.button("🔄 Refresh Live Timings", key=f"ref_bus_{blk['leg_idx']}"):
                        fetch_lta_bus_arrivals.clear()
                        st.rerun()

    # Optional Fine-Tuning of Individual Fetched Legs
    with st.expander("✏️ Override Individual Leg Durations / Waits", expanded=False):
        for idx, leg in enumerate(st.session_state.active_legs):
            st.markdown(f"**{idx + 1}. {leg['title']}**")
            ec1, ec2, ec3 = st.columns(3)
            leg["duration"] = ec1.number_input("Travel (m)", 1, 180, int(leg["duration"]), key=f"ed_d_{idx}")
            if leg["mode"] in ["BUS", "SUBWAY", "TRAM"]:
                leg["wait"] = ec2.number_input("Wait (m)", 0, 60, int(leg["wait"]), key=f"ed_w_{idx}")
                leg["headway"] = ec3.number_input("Headway (m)", 0, 60, int(leg["headway"]), key=f"ed_h_{idx}")

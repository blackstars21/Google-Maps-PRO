import json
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

# Mobile-friendly compact styling
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 3rem; max-width: 680px; }
    .timeline-card {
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

MODE_META = {
    "Walk": {"icon": "🚶", "color": "#2ECC71", "has_wait": False},
    "Bus": {"icon": "🚌", "color": "#F39C12", "has_wait": True},
    "MRT / LRT": {"icon": "🚇", "color": "#3498DB", "has_wait": True},
    "Transfer": {"icon": "🔄", "color": "#9B59B6", "has_wait": True},
    "Wait / Buffer": {"icon": "⏱️", "color": "#95A5A6", "has_wait": False},
}

DEFAULT_PRESETS = {
    "Template: Bus → MRT → Walk": [
        {"mode": "Walk", "label": "Home to Bus Stop", "duration": 5, "wait": 0, "headway": 0},
        {"mode": "Bus", "label": "Feeder Bus to MRT", "duration": 10, "wait": 4, "headway": 10},
        {"mode": "Transfer", "label": "Tap in & down to platform", "duration": 3, "wait": 0, "headway": 0},
        {"mode": "MRT / LRT", "label": "MRT Main Leg", "duration": 22, "wait": 3, "headway": 5},
        {"mode": "Walk", "label": "MRT Exit to Destination", "duration": 6, "wait": 0, "headway": 0},
    ],
    "Template: MRT Interchange → Bus": [
        {"mode": "Walk", "label": "Walk to MRT", "duration": 7, "wait": 0, "headway": 0},
        {"mode": "MRT / LRT", "label": "MRT Leg 1", "duration": 14, "wait": 3, "headway": 5},
        {"mode": "Transfer", "label": "Interchange Walk", "duration": 4, "wait": 0, "headway": 0},
        {"mode": "MRT / LRT", "label": "MRT Leg 2", "duration": 12, "wait": 3, "headway": 5},
        {"mode": "Bus", "label": "Connecting Bus", "duration": 9, "wait": 5, "headway": 12},
        {"mode": "Walk", "label": "Bus Stop to Destination", "duration": 3, "wait": 0, "headway": 0},
    ],
    "Blank Route": [
        {"mode": "Walk", "label": "Start Walk", "duration": 5, "wait": 0, "headway": 0},
    ],
}

# Initialize Session State
if "legs" not in st.session_state:
    st.session_state.legs = [dict(x) for x in DEFAULT_PRESETS["Template: Bus → MRT → Walk"]]
if "anchor_time" not in st.session_state:
    now_sgt = datetime.now(SGT)
    st.session_state.anchor_time = time(now_sgt.hour, now_sgt.minute)


def compute_schedule(legs, anchor_t, planning_mode, walk_mult, extra_buffer):
    today = datetime.now(SGT).date()
    anchor_dt = datetime.combine(today, anchor_t, tzinfo=SGT)

    def leg_effective_move(leg):
        if leg["mode"] == "Walk":
            return max(1, round(leg["duration"] * walk_mult))
        return leg["duration"]

    total_move = 0
    total_wait = 0
    total_best_min = 0
    total_worst_min = 0
    mode_totals = {m: 0 for m in MODE_META}

    for leg in legs:
        move_m = leg_effective_move(leg)
        wait_m = leg.get("wait", 0) if MODE_META[leg["mode"]]["has_wait"] else 0
        headway_m = leg.get("headway", 0) if MODE_META[leg["mode"]]["has_wait"] else 0

        if leg["mode"] == "Wait / Buffer":
            total_wait += move_m
            total_best_min += move_m
            total_worst_min += move_m
            mode_totals["Wait / Buffer"] += move_m
        else:
            total_move += move_m
            total_wait += wait_m
            total_best_min += move_m  # zero transit wait
            total_worst_min += move_m + max(wait_m, headway_m)
            mode_totals[leg["mode"]] += move_m
            mode_totals["Wait / Buffer"] += wait_m

    total_realistic = total_move + total_wait + extra_buffer
    total_best = total_best_min + extra_buffer
    total_worst = total_worst_min + extra_buffer

    if planning_mode == "Depart At":
        leave_dt = anchor_dt
    else:
        leave_dt = anchor_dt - timedelta(minutes=total_realistic)

    # Build step-by-step timeline
    timeline = []
    cursor = leave_dt
    for idx, leg in enumerate(legs):
        meta = MODE_META[leg["mode"]]
        move_m = leg_effective_move(leg)
        wait_m = leg.get("wait", 0) if meta["has_wait"] else 0

        if wait_m > 0:
            w_end = cursor + timedelta(minutes=wait_m)
            timeline.append(
                {
                    "start": cursor,
                    "end": w_end,
                    "duration": wait_m,
                    "mode": "Wait / Buffer",
                    "label": f"Wait for {leg['label'] or leg['mode']}",
                    "color": MODE_META["Wait / Buffer"]["color"],
                    "icon": "⏱️",
                    "is_wait": True,
                }
            )
            cursor = w_end

        m_end = cursor + timedelta(minutes=move_m)
        timeline.append(
            {
                "start": cursor,
                "end": m_end,
                "duration": move_m,
                "mode": leg["mode"],
                "label": leg["label"] or leg["mode"],
                "color": meta["color"],
                "icon": meta["icon"],
                "is_wait": leg["mode"] == "Wait / Buffer",
            }
        )
        cursor = m_end

    if extra_buffer > 0:
        b_end = cursor + timedelta(minutes=extra_buffer)
        timeline.append(
            {
                "start": cursor,
                "end": b_end,
                "duration": extra_buffer,
                "mode": "Wait / Buffer",
                "label": "Safety Buffer",
                "color": "#7F8C8D",
                "icon": "🛡️",
                "is_wait": True,
            }
        )
        cursor = b_end

    return {
        "leave_dt": leave_dt,
        "arrive_realistic": leave_dt + timedelta(minutes=total_realistic),
        "arrive_best": leave_dt + timedelta(minutes=total_best),
        "arrive_worst": leave_dt + timedelta(minutes=total_worst),
        "total_realistic": total_realistic,
        "total_best": total_best,
        "total_worst": total_worst,
        "total_move": total_move,
        "total_wait": total_wait + extra_buffer,
        "mode_totals": mode_totals,
        "timeline": timeline,
    }


# ---------------- HEADER & TIME CONTROLS ----------------
st.title("🚇 SG Transit Estimator")

col_mode, col_time, col_now = st.columns([2, 2, 1])
with col_mode:
    planning_mode = st.radio(
        "Mode",
        ["Depart At", "Arrive By"],
        horizontal=True,
        label_visibility="collapsed",
    )
with col_time:
    anchor_time = st.time_input(
        "Time",
        value=st.session_state.anchor_time,
        step=60,
        label_visibility="collapsed",
    )
    st.session_state.anchor_time = anchor_time
with col_now:
    if st.button("Now", use_container_width=True):
        now_sgt = datetime.now(SGT)
        st.session_state.anchor_time = time(now_sgt.hour, now_sgt.minute)
        st.rerun()

with st.expander("⚙️ Global Adjustments (Walk Pace, Buffer & Presets)", expanded=False):
    c1, c2 = st.columns(2)
    with c1:
        walk_mult = st.slider(
            "Walk speed multiplier",
            min_value=0.60,
            max_value=1.40,
            value=1.00,
            step=0.05,
            help="0.80x = brisk walker (20% faster than Google Maps). 1.20x = slow/rain.",
        )
    with c2:
        extra_buffer = st.number_input(
            "Extra Safety Buffer (min)",
            min_value=0,
            max_value=60,
            value=0,
            step=1,
        )

    st.divider()
    p_col1, p_col2 = st.columns([3, 1])
    with p_col1:
        selected_preset = st.selectbox("Load Template", list(DEFAULT_PRESETS.keys()))
    with p_col2:
        st.write("")
        if st.button("Load", use_container_width=True):
            st.session_state.legs = [dict(x) for x in DEFAULT_PRESETS[selected_preset]]
            st.rerun()

# Compute Schedule
res = compute_schedule(
    st.session_state.legs,
    st.session_state.anchor_time,
    planning_mode,
    walk_mult,
    extra_buffer,
)

# ---------------- TOP SUMMARY DASHBOARD ----------------
st.divider()
m1, m2, m3 = st.columns(3)
m1.metric("🚪 Leave Door", res["leave_dt"].strftime("%H:%M"))
m2.metric("🎯 Realistic Arrival", res["arrive_realistic"].strftime("%H:%M"), f"{res['total_realistic']} min")
m3.metric(
    "😬 If Missed",
    res["arrive_worst"].strftime("%H:%M"),
    f"+{res['total_worst'] - res['total_realistic']} min",
    delta_color="inverse",
)

# Best-case + Active vs Wait breakdown
wait_pct = round((res["total_wait"] / res["total_realistic"]) * 100) if res["total_realistic"] > 0 else 0
parts = []
for m_name, mins in res["mode_totals"].items():
    if mins > 0:
        parts.append(f"{MODE_META[m_name]['icon']} {mins}m")
st.caption(
    f"⚡ **Best Case:** {res['arrive_best'].strftime('%H:%M')} ({res['total_best']} min)  •  "
    f"**Split:** {' | '.join(parts) if parts else '0m'}  •  "
    f"**Wait/Buffer:** {wait_pct}%"
)

# ---------------- VISUAL TIMELINE ----------------
with st.expander("📋 Full Step-by-Step Timeline", expanded=True):
    for item in res["timeline"]:
        st.markdown(
            f"""
            <div class="timeline-card" style="border-left-color: {item['color']};">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <span class="badge" style="background:{item['color']}22; color:{item['color']};">
                            {item['icon']} {item['mode']}
                        </span>
                        <strong>{item['label']}</strong>
                    </div>
                    <div style="font-weight:700; white-space:nowrap;">
                        {item['duration']} min
                    </div>
                </div>
                <div style="font-size:0.85rem; opacity:0.8; margin-top:4px;">
                    {item['start'].strftime('%H:%M')} → {item['end'].strftime('%H:%M')}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

# ---------------- LEG EDITOR ----------------
st.subheader("🛠️ Edit Journey Legs")

# Quick-add buttons
add_cols = st.columns(5)
for i, (m_name, meta) in enumerate(MODE_META.items()):
    if add_cols[i].button(f"+ {meta['icon']}", help=f"Add {m_name}", use_container_width=True):
        default_dur = 5 if m_name == "Walk" else (15 if m_name in ["Bus", "MRT / LRT"] else 3)
        default_wait = 4 if m_name == "Bus" else (3 if m_name == "MRT / LRT" else 0)
        default_hw = 10 if m_name == "Bus" else (5 if m_name == "MRT / LRT" else 0)
        st.session_state.legs.append(
            {
                "mode": m_name,
                "label": f"{m_name} Leg",
                "duration": default_dur,
                "wait": default_wait,
                "headway": default_hw,
            }
        )
        st.rerun()

for idx, leg in enumerate(st.session_state.legs):
    meta = MODE_META[leg["mode"]]
    header_text = (
        f"{idx + 1}. {meta['icon']} {leg['label'] or leg['mode']} — "
        f"{leg['duration']}m" + (f" (+{leg['wait']}m wait)" if meta["has_wait"] and leg["wait"] > 0 else "")
    )
    with st.expander(header_text, expanded=False):
        r1c1, r1c2 = st.columns([1.2, 2])
        with r1c1:
            new_mode = st.selectbox(
                "Mode",
                list(MODE_META.keys()),
                index=list(MODE_META.keys()).index(leg["mode"]),
                key=f"mode_{idx}",
            )
        with r1c2:
            new_label = st.text_input("Label / Stop / Line", value=leg["label"], key=f"label_{idx}")

        if MODE_META[new_mode]["has_wait"]:
            r2c1, r2c2, r2c3 = st.columns(3)
            with r2c1:
                new_dur = st.number_input("Travel (min)", 0, 180, int(leg["duration"]), key=f"dur_{idx}")
            with r2c2:
                new_wait = st.number_input("Est. Wait (min)", 0, 60, int(leg.get("wait", 0)), key=f"wait_{idx}")
            with r2c3:
                new_hw = st.number_input(
                    "Headway (min)",
                    0,
                    60,
                    int(leg.get("headway", 0)),
                    help="Max wait if you just miss the bus/train",
                    key=f"hw_{idx}",
                )
        else:
            new_dur = st.number_input("Duration (min)", 0, 180, int(leg["duration"]), key=f"dur_{idx}")
            new_wait = 0
            new_hw = 0

        # Persist edits
        st.session_state.legs[idx] = {
            "mode": new_mode,
            "label": new_label,
            "duration": new_dur,
            "wait": new_wait,
            "headway": new_hw,
        }

        # Reorder & delete controls
        b1, b2, b3 = st.columns(3)
        if b1.button("⬆️ Up", key=f"up_{idx}", disabled=(idx == 0), use_container_width=True):
            st.session_state.legs[idx - 1], st.session_state.legs[idx] = (
                st.session_state.legs[idx],
                st.session_state.legs[idx - 1],
            )
            st.rerun()
        if b2.button(
            "⬇️ Down",
            key=f"down_{idx}",
            disabled=(idx == len(st.session_state.legs) - 1),
            use_container_width=True,
        ):
            st.session_state.legs[idx + 1], st.session_state.legs[idx] = (
                st.session_state.legs[idx],
                st.session_state.legs[idx + 1],
            )
            st.rerun()
        if b3.button("🗑️ Delete", key=f"del_{idx}", disabled=(len(st.session_state.legs) <= 1), use_container_width=True):
            st.session_state.legs.pop(idx)
            st.rerun()

# ---------------- OPTIONAL LIVE LTA BUS ARRIVAL (v3 API) ----------------
with st.expander("📡 Live LTA Bus Arrival Lookup (Optional)", expanded=False):
    lta_key = st.secrets.get("LTA_ACCOUNT_KEY", "") if hasattr(st, "secrets") else ""
    if not lta_key:
        st.info(
            "Add `LTA_ACCOUNT_KEY = \"your_key\"` in Streamlit Cloud → Settings → Secrets "
            "(free instant registration at datamall.lta.gov.sg) to pull live SG bus timings."
        )
    else:
        lc1, lc2, lc3 = st.columns([2, 1.5, 1])
        stop_code = lc1.text_input("Bus Stop Code (5 digits)", placeholder="e.g. 42091")
        svc_no = lc2.text_input("Service No. (optional)", placeholder="e.g. 170")
        if lc3.button("Check", use_container_width=True) and stop_code.strip():
            try:
                params = {"BusStopCode": stop_code.strip()}
                if svc_no.strip():
                    params["ServiceNo"] = svc_no.strip()
                resp = requests.get(
                    "https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival",
                    headers={"AccountKey": lta_key, "accept": "application/json"},
                    params=params,
                    timeout=10,
                )
                resp.raise_for_status()
                services = resp.json().get("Services", [])
                if not services:
                    st.warning("No active buses found for that stop/service right now.")
                else:
                    now_sgt = datetime.now(SGT)
                    load_map = {"SEA": "🟢", "SDA": "🟡", "LSD": "🔴"}
                    for s in services:
                        etas = []
                        for k in ["NextBus", "NextBus2", "NextBus3"]:
                            b = s.get(k, {})
                            ea = b.get("EstimatedArrival", "")
                            if ea:
                                mins = max(0, round((datetime.fromisoformat(ea) - now_sgt).total_seconds() / 60))
                                load_icon = load_map.get(b.get("Load", ""), "")
                                btype = b.get("Type", "")
                                etas.append(f"{'Arr' if mins == 0 else f'{mins}m'} {load_icon}{btype}")
                        st.write(f"**Bus {s['ServiceNo']}:** " + ("  |  ".join(etas) if etas else "No data"))
            except Exception as e:
                st.error(f"LTA API error: {e}")

# ---------------- SAVE / LOAD ROUTE JSON ----------------
with st.expander("💾 Save / Load Route JSON", expanded=False):
    route_json = json.dumps(st.session_state.legs, indent=2)
    st.download_button(
        "Download Route JSON",
        data=route_json,
        file_name="sg_route.json",
        mime="application/json",
        use_container_width=True,
    )
    uploaded = st.file_uploader("Upload Saved Route JSON", type=["json"])
    if uploaded is not None:
        try:
            loaded = json.load(uploaded)
            if isinstance(loaded, list) and all("mode" in x and "duration" in x for x in loaded):
                st.session_state.legs = loaded
                st.success("Route loaded!")
                st.rerun()
            else:
                st.error("Invalid route JSON format.")
        except Exception as e:
            st.error(f"Failed to read JSON: {e}")

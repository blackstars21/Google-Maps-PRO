"""Streamlit views: search, summary bar, results (timeline, bus picker, map)."""

from __future__ import annotations

import copy
import time
from datetime import datetime, timedelta

import streamlit as st

from .. import clients
from ..config import AUTO_REFRESH_SECONDS, LOADING_MIN_SECONDS, MAX_OPTIONS, PLACE_MIN_SECONDS
from ..engine import (
    is_internal_rail_walk,
    is_sheltered_walk,
    plan_trip,
    route_score,
    simulate,
    weighted_transfers,
)
from ..extras import service_warnings, summary_text
from ..state import (
    MODE_LABELS,
    cfg,
    current_ref_dt,
    favourites,
    find_places,
    mode_code,
    on_edit_search,
    on_mode,
    on_quick,
    on_quick_trip,
    on_return_trip,
    on_swap,
    place_label,
    place_parts,
    run_search,
    save_snapshot,
    ss,
)
from ..stations import (
    BUS_TYPES,
    LOAD_LABELS,
    MODE_STYLE,
    RAIL,
    TRANSIT,
    clean_stop_name,
    line_code,
)
from ..util import (
    compute_cycle_minutes,
    decode_polyline,
    esc,
    hex_to_rgb,
    hm,
    md_escape,
    minutes_between,
    now_sgt,
    stretch,
)
from . import components as C
from .viz import fit_zoom


def flash(kind: str, msg: str | None) -> None:
    if msg:
        ss.flash = (kind, msg)


def search_with_loader(*args, **kwargs):
    """run_search behind the full-screen loading view. Returns (slot, ok, message).
    On success the view is left in `slot`, so it can cover the swap to the results."""
    slot = st.empty()
    slot.markdown(C.loading_html(), unsafe_allow_html=True)
    started = time.monotonic()
    ok, msg = run_search(*args, **kwargs)
    if ok:
        time.sleep(max(0.0, LOADING_MIN_SECONDS - (time.monotonic() - started)))
    else:
        slot.empty()
    return slot, ok, msg


# =============================================================== search screen
def place_field(side: str, label: str, placeholder: str, color: str):
    st.markdown(
        f"<div class='field-lbl'><span class='dot' style='background:{color}' aria-hidden='true'></span>{esc(label)}</div>",
        unsafe_allow_html=True,
    )
    st.text_input(label, key=f"{side}_text", placeholder=placeholder, label_visibility="collapsed")
    quick = ss._quick_map
    if quick:
        st.pills(
            f"{label} quick picks",
            list(quick.keys()),
            key=f"{side}_quick_{ss.quick_ver}",
            on_change=on_quick,
            args=(side,),
            selection_mode="single",
            label_visibility="collapsed",
        )
    q = (ss.get(f"{side}_text") or "").strip()
    if not q:
        ss[f"{side}_seen"] = None
        return None
    fresh = ss.get(f"{side}_seen") != q  # a new entry: play the lookup animation once
    slot = st.empty()
    started = time.monotonic()
    if fresh:
        slot.markdown(C.place_finding_html(), unsafe_allow_html=True)
    matches = find_places(side, q)
    if fresh:
        time.sleep(max(0.0, PLACE_MIN_SECONDS - (time.monotonic() - started)))
        ss[f"{side}_seen"] = q
    if not matches:
        slot.caption(
            f"Nothing found for “{md_escape(q)}”. Try the 6-digit postal code or a station name, e.g. “Bishan MRT”."
        )
        return None
    if len(matches) == 1:
        m = matches[0]
        slot.markdown(C.place_found_html(*place_parts(m), fresh), unsafe_allow_html=True)
        return m
    slot.empty()
    return st.selectbox(f"{label} match", matches, format_func=place_label, label_visibility="collapsed")


TRANSFER_PREFS = {"none": "No preference", "mrt_mrt": "MRT ↔ MRT", "mrt_bus": "MRT ↔ bus"}


def via_field():
    """Optional 'go via' place (e.g. a station). Returns the chosen match or None."""
    with st.expander("Go via a station (optional)", icon=":material/alt_route:"):
        st.text_input(
            "Via",
            key="via_text",
            placeholder="e.g. Farrer Park MRT",
            label_visibility="collapsed",
            help="Forces the route through this place: from -> via, then via -> to.",
        )
        q = (ss.get("via_text") or "").strip()
        if not q:
            return None
        matches = find_places("via", q)
        if not matches:
            st.caption(f"Nothing found for “{md_escape(q)}”. Try a station name, e.g. “Farrer Park MRT”.")
            return None
        if len(matches) == 1:
            st.caption(f"📍 {md_escape(place_label(matches[0]))}")
            return matches[0]
        return st.selectbox("Via match", matches, format_func=place_label, label_visibility="collapsed")


def search_panel() -> None:
    quick = {f"★ {n}": item for n, item in favourites().items()}
    for r in ss.recents:
        lbl = clean_stop_name(r["SEARCHVAL"])
        lbl = "🕘 " + (lbl[:22] + "…" if len(lbl) > 23 else lbl)
        quick.setdefault(lbl, r)
    ss._quick_map = quick

    with st.container(border=True):
        o_choice = place_field("origin", "From", "Station, place or postal code", "#16A34A")
        with st.container(key="swaprow"):
            st.button("", icon=":material/swap_vert:", help="Swap From and To", on_click=on_swap)
        d_choice = place_field("dest", "To", "Station, place or postal code", "#DC2626")
        v_choice = via_field()
        st.segmented_control(
            "When",
            list(MODE_LABELS.values()),
            key="time_mode",
            on_change=on_mode,
            selection_mode="single",
            label_visibility="collapsed",
        )
        st.toggle(
            "☂ Rain mode",
            key="rain_mode",
            help="Ranks routes by time spent walking in the open. Underground links, MRT interchanges and "
            "sheltered walks count as dry (mark any walk as sheltered under Edit legs).",
        )
        c1, c3 = st.columns([2.1, 2.3], vertical_alignment="center")
        with c1:
            if ss.time_mode == "Now":
                st.markdown(f"<div class='now-chip tnum'>Now · {hm(now_sgt())}</div>", unsafe_allow_html=True)
            else:
                st.time_input("Time", key="trip_time", step=60, label_visibility="collapsed")
        with c3:
            go = st.button(
                "Find routes",
                icon=":material/search:",
                type="primary",
                disabled=not (o_choice and d_choice),
                **stretch(st.button),
            )

    if go and o_choice and d_choice:
        s_ll = f"{o_choice['LATITUDE']},{o_choice['LONGITUDE']}"
        e_ll = f"{d_choice['LATITUDE']},{d_choice['LONGITUDE']}"
        if s_ll == e_ll:
            st.warning("Start and destination are the same place.")
            return
        _, ok, msg = search_with_loader(s_ll, e_ll, o_choice["SEARCHVAL"], d_choice["SEARCHVAL"], via=v_choice)
        if ok:
            flash("info", msg)
            st.rerun()
        else:
            st.warning(msg)

    if not ss.trip:
        quick_trips()


def quick_trips() -> None:
    """One-tap trips between your favourites (e.g. Home ⇄ Work)."""
    favs = list(favourites().values())
    pairs = [(a, b) for a in favs for b in favs if a is not b][:4]
    if not pairs:
        st.markdown(
            "<div class='empty-card'><div class='ttl'>Where to?</div>"
            "<div class='sub'>Search above — or add <code>[favourites]</code> to your secrets "
            "for one-tap trips like Home → Work.</div></div>",
            unsafe_allow_html=True,
        )
        return
    st.markdown(
        "<div class='field-lbl' style='margin:14px 0 6px'>Quick trips · leave now</div>", unsafe_allow_html=True
    )
    cols = st.columns(2)
    for i, (a, b) in enumerate(pairs):
        with cols[i % 2]:
            st.button(
                f"{a['SEARCHVAL']}  →  {b['SEARCHVAL']}",
                key=f"qt_{i}",
                icon=":material/bolt:",
                on_click=on_quick_trip,
                args=(a, b),
                **stretch(st.button),
            )


def summary_bar() -> None:
    trip = ss.trip
    m = mode_code()
    when = (
        "Leave now"
        if m == "now"
        else (f"Arrive by {ss.trip_time:%H:%M}" if m == "arr" else f"Leave {ss.trip_time:%H:%M}")
    )
    st.markdown(
        f"<div class='sr-only' role='status'>Routes from {esc(clean_stop_name(trip['origin_name']))} "
        f"to {esc(clean_stop_name(trip['dest_name']))}: {len(trip['options'])} options. {esc(when)}.</div>",
        unsafe_allow_html=True,
    )
    with st.container(key="sumbar"):
        c1, c2, c3 = st.columns([3.6, 0.9, 1.2], vertical_alignment="center")
        with c1:
            st.markdown(
                C.summary_html(
                    clean_stop_name(trip["origin_name"]) or "Origin",
                    clean_stop_name(trip["dest_name"]) or "Destination",
                    when,
                ),
                unsafe_allow_html=True,
            )
        with c2:
            st.button(
                "",
                icon=":material/swap_horiz:",
                help="Return trip, leaving now",
                on_click=on_return_trip,
                **stretch(st.button),
            )
        with c3:
            st.button("Edit", on_click=on_edit_search, **stretch(st.button))


# ================================================================ bus picker
def bus_picker(b, leg) -> None:
    bus = b.get("bus")
    reach = b["reach"]
    with st.expander(
        f"Bus {b['route']} · choose a bus or another service (at stop {hm(reach)})", icon=":material/directions_bus:"
    ):
        if not bus or not bus.get("window"):
            err = clients.bus_stop(b["stop_code"])[1]
            st.caption(err or "Live arrivals show up within 45 min of departure.")
            return
        if bus.get("all_before"):
            st.caption(f"All live buses arrive before {hm(reach)}, so later ones are projected from the live headway.")
        window = bus["window"]
        st.markdown(C.bus_axis_html(reach, window), unsafe_allow_html=True)
        cols = st.columns(len(window))
        for w_i, item in enumerate(window):
            wb = item["bus"]
            diff = minutes_between(reach, wb["eta"])
            rel = f"{abs(diff)}m early" if diff < 0 else ("as you arrive" if diff == 0 else f"{diff}m wait")
            info = (
                " · ".join(
                    x
                    for x in (
                        LOAD_LABELS.get(wb.get("load"), ""),
                        BUS_TYPES.get(wb.get("type"), ""),
                        "♿" if wb.get("wab") else "",
                    )
                    if x
                )
                or "—"
            )
            is_pick = bool(bus.get("picked") and abs((wb["eta"] - bus["eta"]).total_seconds()) < 60)
            with cols[w_i]:
                st.markdown(C.bus_card_html(item, wb, rel, info, is_pick, bus.get("picked")), unsafe_allow_html=True)
                if st.button(
                    "Take this",
                    key=f"pick_{ss.route_ver}_{b['leg_idx']}_{w_i}",
                    disabled=diff < 0,
                    **stretch(st.button),
                ):
                    ss.active_legs[b["leg_idx"]]["picked_eta"] = wb["eta"].isoformat()
                    st.rerun()

        a1, a2 = st.columns(2)
        with a1:
            if st.button(
                "Back to auto",
                icon=":material/undo:",
                key=f"auto_{ss.route_ver}_{b['leg_idx']}",
                disabled=not leg.get("picked_eta"),
                **stretch(st.button),
            ):
                ss.active_legs[b["leg_idx"]]["picked_eta"] = None
                st.rerun()
        with a2:
            if st.button(
                "Refresh ETAs",
                icon=":material/refresh:",
                key=f"ref_{ss.route_ver}_{b['leg_idx']}",
                **stretch(st.button),
            ):
                clients.clear_bus_cache()
                st.rerun()

        stop_map, _ = clients.bus_stop(b["stop_code"])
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
                    if st.button(
                        f"{o_svc} · {hm(o_eta)} ({o_wait}m)",
                        key=f"sw_{ss.route_ver}_{b['leg_idx']}_{o_svc}",
                        **stretch(st.button),
                    ):
                        lg = ss.active_legs[b["leg_idx"]]
                        lg["route"] = o_svc
                        lg["picked_eta"] = o_eta.isoformat()
                        st.rerun()


# ====================================================================== map
def _is_dark() -> bool:
    try:
        return st.context.theme.type == "dark"
    except Exception:  # noqa: BLE001 - older Streamlit
        return False


def render_map(plan, legs, trip) -> None:
    try:
        import pydeck as pdk
    except ImportError:
        st.caption("pydeck isn't available.")
        return
    paths, nodes = [], []
    for b in plan["blocks"]:
        if b["type"] != "leg":
            continue
        leg = legs[b["leg_idx"]]
        pts = decode_polyline(leg.get("geom", ""))
        if len(pts) >= 2:
            paths.append({"path": pts, "color": hex_to_rgb(b["color"]), "name": b["title"]})
        if b["mode"] in TRANSIT:  # boarding / alighting points
            for ll, nm in ((leg.get("from_ll"), leg["from_name"]), (leg.get("to_ll"), leg["to_name"])):
                if ll:
                    lat, lon = map(float, ll.split(","))
                    nodes.append({"position": [lon, lat], "color": hex_to_rgb(b["color"]), "name": nm})
    if not paths:
        st.caption("No route geometry available for this trip.")
        return
    lons = [p[0] for x in paths for p in x["path"]]
    lats = [p[1] for x in paths for p in x["path"]]
    zoom = fit_zoom(max(lons) - min(lons), max(lats) - min(lats))
    ends = []
    for ll, col, name in ((trip["start_ll"], [22, 163, 74], "Start"), (trip["end_ll"], [220, 38, 38], "Destination")):
        lat, lon = map(float, ll.split(","))
        ends.append({"position": [lon, lat], "color": col, "name": name})
    deck = pdk.Deck(
        layers=[
            pdk.Layer(  # casing: keeps routes legible on any basemap, light or dark
                "PathLayer",
                data=paths,
                get_path="path",
                get_color=[24, 24, 27, 230] if _is_dark() else [255, 255, 255, 235],
                width_min_pixels=9,
                rounded=True,
            ),
            pdk.Layer(
                "PathLayer",
                data=paths,
                get_path="path",
                get_color="color",
                width_min_pixels=5,
                rounded=True,
                pickable=True,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                data=nodes,
                get_position="position",
                get_fill_color=[255, 255, 255],
                get_line_color="color",
                stroked=True,
                line_width_min_pixels=3,
                radius_min_pixels=5,
                get_radius=25,
                pickable=True,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                data=ends,
                get_position="position",
                get_fill_color="color",
                stroked=True,
                get_line_color=[255, 255, 255],
                line_width_min_pixels=2,
                radius_min_pixels=8,
                get_radius=40,
                pickable=True,
            ),
        ],
        initial_view_state=pdk.ViewState(
            latitude=(min(lats) + max(lats)) / 2, longitude=(min(lons) + max(lons)) / 2, zoom=zoom
        ),
        map_provider="carto",
        map_style="dark" if _is_dark() else "light",
        tooltip={"text": "{name}"},
    )
    st.pydeck_chart(deck)


# ================================================================== results
def _toolbar(legs, rv):
    """Popovers that edit legs / config. Rendered BEFORE ranking so every number
    on screen reflects the new values in the same run (the old code lagged by one)."""
    cal = ss.calibration
    c = cfg()
    walk_idx = [i for i, lg in enumerate(legs) if lg["mode"] == "WALK" and not is_internal_rail_walk(legs, i)]
    stop_opts = [
        {"leg_idx": i, "mode": lg["mode"], "route": lg["route"], "stop_name": s["name"], "rem_min": s["rem_min"]}
        for i, lg in enumerate(legs)
        if lg["mode"] in TRANSIT
        for s in lg.get("stops", [])[:-1]
    ]
    n_bikes = sum(1 for i in walk_idx if legs[i].get("use_bike"))
    (tb1, tb2), (tb3, tb4) = st.columns(2), st.columns(2)

    with tb1:
        with st.popover("Synced" if cal else "On board", icon=":material/near_me:", **stretch(st.popover)):
            if stop_opts:
                st.caption("On a bus or train already? Pick your current stop and the plan restarts from now.")
                pick = st.selectbox(
                    "Current stop",
                    stop_opts,
                    key=f"cal_sel_{rv}",
                    format_func=lambda x: (
                        f"{MODE_STYLE[x['mode']]['icon']} {x['route']} · {x['stop_name']} ({x['rem_min']}m left)"
                    ),
                )
                b1, b2 = st.columns([2, 1])
                if b1.button("I'm here", type="primary", **stretch(st.button)):
                    ss.calibration = {**pick, "cal_dt": now_sgt().isoformat()}
                    clients.clear_bus_cache()
                    st.rerun()
                if b2.button("Reset", disabled=cal is None, **stretch(st.button)):
                    ss.calibration = None
                    st.rerun()
            else:
                st.caption("This route has no bus or train legs.")

    with tb2:
        with st.popover(
            f"Bike ({n_bikes})" if n_bikes else "Bike", icon=":material/directions_bike:", **stretch(st.popover)
        ):
            if walk_idx:
                st.caption("Swap any walk for a bike (bike-share, PMD or your own):")
                for w in walk_idx:
                    lg = legs[w]
                    w_m = max(1, round(lg["duration"] / c["walk_speed"]))
                    b_m = compute_cycle_minutes(lg.get("dist_m", 0), c["bike_speed"], c["bike_lock_min"])
                    lg["use_bike"] = st.checkbox(
                        f"To {md_escape(lg['to_name'])} ({lg.get('dist_m', 0)} m) · {w_m}m → {b_m}m",
                        value=bool(lg.get("use_bike")),
                        key=f"bike_{rv}_{w}",
                    )
                st.divider()
                st.slider(
                    "Riding speed (km/h)",
                    8.0,
                    20.0,
                    step=0.5,
                    key="bike_speed",
                    help="Average pavement speed. Traffic-light time (~30 s per 350 m) is added for you.",
                )
                st.number_input("Unlock + lock time (min)", 0, 6, step=1, key="bike_lock_min")
            else:
                st.caption("No walking legs on this route.")

    with tb3:
        with st.popover("Settings", icon=":material/tune:", **stretch(st.popover)):
            if not ss.search_open:  # the open search panel already has this toggle (same key)
                st.toggle("☂ Rain mode (avoid walking outdoors)", key="rain_mode")
            st.slider("Walking pace (1.2× = faster)", 0.70, 1.50, step=0.05, key="walk_speed")
            st.toggle("Add MRT entry, exit & interchange time", key="use_station_buffers")
            st.number_input("Extra safety buffer (min)", 0, 30, step=1, key="extra_buffer")
            st.selectbox(
                "Preferred change type",
                list(TRANSFER_PREFS),
                format_func=TRANSFER_PREFS.get,
                key="transfer_pref",
                help="Between routes with the same number of changes, favour this kind - as long as it costs "
                "no more than 7 min extra. Only affects ranking.",
            )
            st.slider(
                "Transfer hassle (0 = fastest only)",
                0.0,
                2.0,
                step=0.25,
                key="hassle_weight",
                help="Only affects how routes are ranked. It's never added to the times shown.",
            )

    with tb4:
        with st.popover("Edit legs", icon=":material/edit_note:", **stretch(st.popover)):
            st.caption("Override any leg (minutes).")
            for i, lg in enumerate(legs):
                st.markdown(f"**{i + 1}. {MODE_STYLE[lg['mode']]['icon']} {md_escape(lg['title'])}**")
                e1, e2, e3 = st.columns(3)
                lg["duration"] = e1.number_input("Ride/walk", 1, 180, int(lg["duration"]), key=f"ed_d_{rv}_{i}")
                if lg["mode"] in TRANSIT:
                    lg["wait"] = e2.number_input(
                        "Wait", 0, 60, int(lg["wait"]), key=f"ed_w_{rv}_{i}", help="Used when no live bus data applies."
                    )
                    lg["headway"] = e3.number_input("Headway", 0, 60, int(lg["headway"]), key=f"ed_h_{rv}_{i}")
                if lg["mode"] in RAIL:
                    s1, s2 = st.columns(2)
                    lg["entry_buf"] = s1.number_input(
                        "Entry", 0, 15, int(lg.get("entry_buf", 0)), key=f"ed_en_{rv}_{i}"
                    )
                    lg["exit_buf"] = s2.number_input("Exit", 0, 15, int(lg.get("exit_buf", 0)), key=f"ed_ex_{rv}_{i}")
                if lg["mode"] == "WALK" and not is_internal_rail_walk(legs, i):
                    lg["sheltered"] = st.checkbox(
                        "Sheltered / underground (counts as dry in rain mode)",
                        value=is_sheltered_walk(legs, i),
                        key=f"ed_sh_{rv}_{i}",
                    )


def results_view() -> None:
    trip = ss.trip
    if not trip or not ss.active_legs:
        return
    now = now_sgt()
    mode = mode_code()
    ref = current_ref_dt(now)
    options = trip["options"]
    sel = min(ss.selected, len(options) - 1)
    cal = ss.calibration
    rv = ss.route_ver
    legs = ss.active_legs

    # Visual order is fixed by creating containers up front; execution order is
    # free — so the tools can apply edits BEFORE anything is ranked or drawn.
    cards_box = st.container()
    alerts_box = st.container()
    main_box = st.container()
    tools_box = st.container()

    # Warm live bus data for every candidate in parallel (one round-trip, not N).
    if cal or abs(ref - now) <= timedelta(hours=2):
        clients.prefetch_bus_stops(lg["stop_code"] for o in options for lg in o["legs"] if lg["mode"] == "BUS")

    with tools_box:
        st.markdown("<div class='sec-lbl' role='heading' aria-level='2'>Adjust this trip</div>", unsafe_allow_html=True)
        _toolbar(legs, rv)
    c = cfg()

    # ---- Route options (re-ranked live every refresh) ----
    ranked = []
    for idx, opt in enumerate(options):
        opt_legs = legs if idx == sel else opt["legs"]
        p = plan_trip(opt_legs, c, ref, mode, now)
        score, n_tr = route_score(p, opt_legs, c)
        ranked.append((score, p["total"], idx, p, n_tr, opt_legs))
    ranked.sort(key=lambda x: (x[0], x[1]))
    # Show the best few, but never hide the route the user has open.
    shown = ranked[:MAX_OPTIONS]
    if all(r[2] != sel for r in shown):
        shown[-1] = next(r for r in ranked if r[2] == sel)

    tags = C.route_tags([(r[1], options[r[2]].get("fare"), r[4]) for r in shown])
    with cards_box:
        cols = st.columns(len(shown))
        for rank, (_, total, idx, p, n_tr, opt_legs) in enumerate(shown):
            chain = (
                " ".join(f"{MODE_STYLE[lg['mode']]['icon']} {lg['route']}" for lg in opt_legs if lg["mode"] in TRANSIT)
                or "🚶 Walk"
            )
            when = f"leave {hm(p['start'])}" if mode == "arr" else f"arrive {hm(p['arrive'])}"
            chg = "Direct" if n_tr == 0 else f"{n_tr} chg"
            fare = options[idx].get("fare")
            line3 = f"{chg} · S\\${fare}" if fare else chg
            if c["rain_mode"]:
                line3 += f" · ☂ {p['exposed_walk']}m outdoors"
            with cols[rank]:
                if st.button(
                    f":gray[{tags[rank].upper()}]\n**{total} min**\n{when}\n{chain}\n{line3}",
                    key=f"opt_{rv}_{idx}",
                    type="primary" if idx == sel else "secondary",
                    **stretch(st.button),
                ):
                    if idx != sel:
                        ss.selected = idx
                        ss.active_legs = copy.deepcopy(options[idx]["legs"])
                        ss.route_ver += 1
                        ss.calibration = None
                        st.query_params["r"] = str(idx)
                        st.rerun()

    with cards_box:
        st.markdown(
            C.compare_html(
                [
                    (
                        " ".join(lg["route"] for lg in opt_legs if lg["mode"] in TRANSIT) or "Walk",
                        p,
                        idx == sel,
                    )
                    for _, _, idx, p, _, opt_legs in shown
                ]
            ),
            unsafe_allow_html=True,
        )

    if c["rain_mode"]:
        exposed = next(p["exposed_walk"] for _, _, idx, p, _, _ in ranked if idx == sel)
        if exposed >= 5:
            st.caption(
                f"☂ {exposed} min of this route is walked outdoors. If you know a covered or underground link, "
                "mark that walk as sheltered under Edit legs."
            )
        else:
            st.caption(f"☂ Mostly covered: {exposed} min outdoors.")

    # ---- MRT disruption alerts relevant to this route ----
    with alerts_box:
        rail_lines = {line_code(lg["route"]) for lg in legs if lg["mode"] in RAIL and lg.get("route")}
        if rail_lines:
            segs, msgs = clients.train_alerts()
            for a in segs:
                if a["line"] in rail_lines:
                    extra = f" Free shuttle: {a['shuttle']}." if a.get("shuttle") else ""
                    st.error(
                        f"**{a['line']} line disruption.** {md_escape(a['stations'])} "
                        f"({md_escape(a['direction'])}).{md_escape(extra)}",
                        icon=":material/warning:",
                    )
            for msg in msgs:
                if any(f"{ln}L" in msg.upper() or f"{ln} LINE" in msg.upper() for ln in rail_lines):
                    st.warning(md_escape(msg), icon=":material/campaign:")

    plan = plan_trip(legs, c, ref, mode, now, cal)
    opt = options[sel]
    # Arrive-by whose leave-by has already passed: show the "leave now" outcome instead.
    if mode == "arr" and not cal and not plan.get("late") and plan["start"] < now - timedelta(minutes=1):
        plan = simulate(legs, now.replace(second=0, microsecond=0), c, live=True)
        plan.update(target=ref, passed=True)

    with main_box:
        # ---- Plan for the selected route ----

        if cal:
            note = ""
            if mode == "arr":
                d = minutes_between(plan["arrive"], ref)
                note = f" · ✅ **{d}m early** for {hm(ref)}" if d >= 0 else f" · ⚠️ **{-d}m late** for {hm(ref)}"
            st.info(
                f"Synced on **{MODE_STYLE[cal['mode']]['icon']} {md_escape(cal['route'])}** at "
                f"**{md_escape(cal['stop_name'])}** ({hm(datetime.fromisoformat(cal['cal_dt']))}){note}",
                icon=":material/near_me:",
            )
        elif mode == "arr" and (plan.get("late") or plan.get("passed")):
            late_by = minutes_between(ref, plan["arrive"])
            st.warning(
                f"You can't arrive by {hm(ref)} any more. Leaving now gets you there at {hm(plan['arrive'])}"
                + (f" ({late_by}m late)." if late_by > 0 else ", still in time.")
                + " Try a later arrival time or a faster route."
            )

        st.markdown(
            C.hero_html(plan, mode, now, cal, opt.get("fare"), opt.get("walk_m", 0), weighted_transfers(legs)[1]),
            unsafe_allow_html=True,
        )

        h = clients.lta_health()
        if plan["live"] and any(lg["mode"] == "BUS" for lg in legs):
            if h["state"] == "nokey":
                st.markdown(
                    C.banner_html(
                        "alert",
                        "Live bus times are off — add LTA_ACCOUNT_KEY to your secrets. Showing scheduled waits.",
                    ),
                    unsafe_allow_html=True,
                )
            elif h["state"] == "down":
                st.markdown(
                    C.banner_html(
                        "alert", "LTA live data isn't responding right now; showing the last known or scheduled times."
                    ),
                    unsafe_allow_html=True,
                )

        for w in service_warnings(plan):
            st.warning(md_escape(w), icon=":material/schedule:")

        sl = plan.get("slack")
        if sl and mode != "arr" and not cal and sl["mins"] >= 2:
            st.markdown(C.slack_html(sl), unsafe_allow_html=True)

        # ---- Timeline ----
        for b in plan["blocks"]:
            if b["type"] == "connector":
                st.markdown(C.connector_html(b), unsafe_allow_html=True)
                continue
            leg = legs[b["leg_idx"]]
            picker = f"buspick_{b['leg_idx']}" if b["mode"] == "BUS" and b["stop_code"] and not b["is_cal"] else ""
            st.markdown(C.leg_html(b, leg, picker), unsafe_allow_html=True)
            if picker:
                with st.container(key=picker):  # indented under its leg card (styles.py)
                    bus_picker(b, leg)
        st.markdown(C.arrive_html(trip["dest_name"], plan["arrive"]), unsafe_allow_html=True)

    # ---- Map + actions ----
    st.write("")
    if st.toggle("Show route map", key="show_map"):
        render_map(plan, legs, trip)

    with st.expander("Share this trip", icon=":material/ios_share:"):
        st.code(
            summary_text(plan, legs, trip["origin_name"], trip["dest_name"], mode),
            language=None,
            wrap_lines=True,
        )

    f1, f2 = st.columns(2)
    with f1:
        gmaps = (
            f"https://www.google.com/maps/dir/?api=1&origin={trip['start_ll']}"
            f"&destination={trip['end_ll']}&travelmode=transit"
        )
        st.link_button("Open in Google Maps", gmaps, icon=":material/open_in_new:", **stretch(st.link_button))
    with f2:
        if st.button(
            "Re-plan from now" if mode == "now" else "Re-plan",
            key="replan",
            icon=":material/refresh:",
            **stretch(st.button),
        ):
            clients.clear_bus_cache()
            ok, msg = run_search(trip["start_ll"], trip["end_ll"], trip["origin_name"], trip["dest_name"], fresh=True)
            if ok:
                flash("info", msg)
                st.rerun()
            st.warning(msg)

    live_txt = (
        f"Live · updated {now:%H:%M:%S} · refreshes every {AUTO_REFRESH_SECONDS}s"
        if plan["live"]
        else "Using scheduled times. Live bus data kicks in within 45 min of departure."
    )
    st.markdown(
        f"<div class='foot-note'>{esc(live_txt)}<br>Bookmark this page to reopen this trip.<br>"
        "Routing © OneMap / SLA · Bus &amp; train data © LTA DataMall · Search © OpenStreetMap contributors</div>",
        unsafe_allow_html=True,
    )
    save_snapshot()


def results_live() -> bool:
    now = now_sgt()
    return bool(ss.calibration) or mode_code() == "now" or abs(current_ref_dt(now) - now) <= timedelta(minutes=60)


def render_results() -> None:
    st.fragment(run_every=AUTO_REFRESH_SECONDS if results_live() else None)(results_view)()

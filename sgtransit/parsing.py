"""OneMap itinerary → our JSON-serialisable leg model."""

from __future__ import annotations

from .stations import MODE_STYLE, RAIL, TRANSIT, clean_stop_name, lookup_station_buffer


def _ll(obj) -> str:
    lat, lon = obj.get("lat"), obj.get("lon")
    return f"{lat},{lon}" if lat is not None and lon is not None else ""


def parse_itinerary(itin: dict, dest_label: str = "") -> dict:
    legs: list[dict] = []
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

        # Skip redundant stub walks (<=120 m) into/out of a rail station: the station
        # entry/exit buffer already models that street<->platform time, so keeping the
        # stub would double-count it. (The original only matched the walk's *destination*,
        # so a stub walking OUT of the exit station was never dropped.)
        if mode == "WALK" and dist_m <= 120:
            if i == len(raw_legs) - 1 and legs and legs[-1]["mode"] in RAIL:
                station = legs[-1]["to_name"].lower()
                if station in (from_name.lower(), to_name.lower()):
                    continue
            if i == 0 and len(raw_legs) > 1 and str(raw_legs[1].get("mode", "")).upper() in RAIL:
                station = clean_stop_name((raw_legs[1].get("from") or {}).get("name", "")).lower()
                if station in (from_name.lower(), to_name.lower()):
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
                nodes.append(
                    {
                        "name": clean_stop_name(s.get("name", "Stop")),
                        "code": s.get("stopCode", ""),
                        "ts": s.get("arrival") or s.get("departure") or 0,
                    }
                )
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

        legs.append(
            {
                "mode": mode,
                "title": title,
                "subtitle": subtitle,
                "route": route_short,
                "from_name": from_name,
                "to_name": to_name,
                "from_ll": _ll(from_obj),
                "to_ll": _ll(to_obj),
                "stop_code": stop_code,
                "to_stop_code": to_stop_code,
                "dist_m": dist_m,
                "num_stops": num_stops,
                "stops": stops,
                "duration": dur_min,
                "wait": wait_min,
                "headway": 10 if mode == "BUS" else (5 if mode in RAIL else 0),
                "entry_buf": entry_buf,
                "exit_buf": exit_buf,
                "geom": (lg.get("legGeometry") or {}).get("points", ""),
                "use_bike": False,
                "picked_eta": None,
            }
        )

    fare = itin.get("fare")
    try:
        fare = f"{float(fare):.2f}" if fare not in (None, "") else None
    except (TypeError, ValueError):
        fare = None
    return {"legs": legs, "fare": fare, "walk_m": round(itin.get("walkDistance", 0) or 0)}

"""Commuter helpers: shareable trip text and first/last-service warnings.

Pure functions over a simulated plan (see engine.simulate) — no Streamlit, no network.
Service hours are *approximate* (no timetable API is used), so warnings are phrased
as "check", never as a verdict.
"""

from __future__ import annotations

from datetime import datetime, time

from .stations import RAIL, line_code
from .util import hm

# Approximate MRT/LRT operating window across lines (first trains ~05:00-05:30,
# last trains ~23:00-00:30 depending on line/station/day).
RAIL_FIRST = time(5, 30)
RAIL_LAST = time(23, 30)
# Regular bus services are essentially absent between these hours (night services excepted).
BUS_QUIET_FROM = time(0, 30)
BUS_QUIET_TO = time(5, 30)


def _chain(legs: list[dict]) -> str:
    parts = []
    for lg in legs:
        if lg["mode"] in RAIL:
            code = line_code(lg.get("route", "")) or "MRT"
        elif lg["mode"] == "BUS":
            code = f"bus {lg.get('route', '')}".strip()
        else:
            continue
        if not parts or parts[-1] != code:
            parts.append(code)
    return " → ".join(parts) or "walk"


def summary_text(plan: dict, legs: list[dict], origin: str = "", dest: str = "", mode: str = "now") -> str:
    """e.g. 'Home → Work\\nLeave 08:14 · arrive 08:51 via EW → bus 190 (37 min)'."""
    head = f"{origin} → {dest}\n" if origin and dest else ""
    line = f"Leave {hm(plan['start'])} · arrive {hm(plan['arrive'])} via {_chain(legs)} ({plan['total']} min)"
    if mode == "arr" and plan.get("target"):
        line += f" · target {hm(plan['target'])}"
    return head + line


def _t(dt: datetime) -> time:
    return dt.time().replace(second=0, microsecond=0)


def service_warnings(plan: dict) -> list[str]:
    """Heuristic first/last-service notices for the legs of a simulated plan."""
    out: list[str] = []
    for b in plan.get("blocks", []):
        if b.get("type") != "leg" or b.get("is_cal"):
            continue
        t = _t(b["reach"])
        name = b.get("route") or ""
        if b["mode"] in RAIL:
            if t >= RAIL_LAST or t < RAIL_FIRST:
                out.append(
                    f"You'd board {name or 'the train'} around {hm(b['reach'])}. MRT service is thin before "
                    f"{RAIL_FIRST:%H:%M} and after about {RAIL_LAST:%H:%M} (last trains vary by line and "
                    "station), so check the last/first train."
                )
        elif b["mode"] == "BUS":
            bus = b.get("bus") or {}
            if BUS_QUIET_FROM <= t < BUS_QUIET_TO and not bus.get("live"):
                out.append(
                    f"Bus {name} is unlikely to be running around {hm(b['reach'])} "
                    "(regular services stop after midnight; night services are different)."
                )
    return out

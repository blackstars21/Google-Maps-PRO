"""Pure helpers: time, formatting, geometry, escaping. No I/O."""

from __future__ import annotations

import html
import re
from datetime import datetime, time, timedelta

from .config import COORD_RE, SG_BBOX, SGT, secret


def esc(x) -> str:
    """HTML-escape anything that goes into unsafe_allow_html markup."""
    return html.escape(str(x), quote=True)


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|~<>$])")


def md_escape(x) -> str:
    """Escape Markdown (and `$`, which Streamlit treats as LaTeX) in place names."""
    return _MD_SPECIAL.sub(r"\\\1", str(x))


_token = [""]  # set by clients.onemap_token via register_token


def register_token(tok: str) -> None:
    _token[0] = str(tok or "")


_SECRET_KEYS = ("ONEMAP_PASSWORD", "LTA_ACCOUNT_KEY", "ONEMAP_EMAIL")


def redact(x, limit: int = 300) -> str:
    """Text that is safe to show in the UI / logs: configured secrets removed, length capped."""
    text = str(x)
    for key in _SECRET_KEYS:
        val = str(secret(key) or "")
        if len(val) >= 4:
            text = text.replace(val, "***")
    tok = _token[0]  # a cached OneMap token is a credential too
    if len(tok) >= 8:
        text = text.replace(tok, "***")
    return text[:limit]


def now_sgt() -> datetime:
    return datetime.now(SGT)


def parse_dt_sgt(s) -> datetime:
    """ISO string -> aware datetime in Singapore time. A naive string is taken as
    Singapore local time (never the server's zone, which on a cloud host is UTC)."""
    dt = datetime.fromisoformat(str(s))
    return dt.replace(tzinfo=SGT) if dt.tzinfo is None else dt.astimezone(SGT)


def hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def minutes_between(a: datetime, b: datetime) -> int:
    return round((b - a).total_seconds() / 60)


def parse_hhmm(s) -> time | None:
    if not s or ":" not in str(s):
        return None
    try:
        hh, mm = map(int, str(s).split(":")[:2])
        return time(hh, mm)
    except ValueError:
        return None


def resolve_ref_dt(t: time, now: datetime) -> datetime:
    """Attach a date to a clock time. A time well in the past means tomorrow
    (e.g. planning 'arrive by 00:30' at 23:40)."""
    dt = datetime.combine(now.date(), t, tzinfo=SGT)
    if dt < now - timedelta(hours=3):
        dt += timedelta(days=1)
    return dt


def fmt_rel_mins(mins: int) -> str:
    if mins <= 0:
        return "now"
    if mins < 60:
        return f"in {mins}m"
    h, m = divmod(mins, 60)
    return f"in {h}h {m}m" if m else f"in {h}h"


def in_singapore(lat: float, lon: float) -> bool:
    la0, la1, lo0, lo1 = SG_BBOX
    return la0 <= lat <= la1 and lo0 <= lon <= lo1


def parse_coord(s) -> tuple[float, float] | None:
    """'1.3,103.8' → (1.3, 103.8) if it parses *and* lies in Singapore, else None."""
    m = COORD_RE.match(str(s or ""))
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if in_singapore(lat, lon) else None


def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance in metres between two (lat, lon) points."""
    from math import asin, cos, radians, sin, sqrt

    (la1, lo1), (la2, lo2) = a, b
    h = sin(radians(la2 - la1) / 2) ** 2 + cos(radians(la1)) * cos(radians(la2)) * sin(radians(lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def hex_to_rgb(h: str) -> list[int]:
    h = h.lstrip("#")
    return [int(h[i : i + 2], 16) for i in (0, 2, 4)]


def compute_cycle_minutes(dist_m, bike_speed_kmh, bike_lock_min) -> int:
    if dist_m <= 0:
        return 1
    ride_min = (dist_m / 1000.0) / max(5.0, bike_speed_kmh) * 60.0
    light_min = (dist_m / 350.0) * 0.5  # ~30 s of traffic lights every 350 m
    return max(1, round(ride_min + light_min + bike_lock_min))


def decode_polyline(encoded: str) -> list[list[float]]:
    """Google encoded-polyline → [[lon, lat], ...] (pydeck order)."""
    pts, idx, lat, lng = [], 0, 0, 0
    try:
        while idx < len(encoded):
            for which in (0, 1):
                shift = result = 0
                while True:
                    b = ord(encoded[idx]) - 63
                    idx += 1
                    result |= (b & 0x1F) << shift
                    shift += 5
                    if b < 0x20:
                        break
                delta = ~(result >> 1) if result & 1 else result >> 1
                if which == 0:
                    lat += delta
                else:
                    lng += delta
            pts.append([lng / 1e5, lat / 1e5])
    except IndexError:
        pass
    return pts


_STRETCH_CACHE: dict = {}


def stretch(fn) -> dict:
    """Full-width kwargs that work across Streamlit versions
    (`width="stretch"` on new releases, `use_container_width=True` on older)."""
    import inspect

    name = getattr(fn, "__qualname__", repr(fn))
    if name not in _STRETCH_CACHE:
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            params = {}
        if "width" in params:
            _STRETCH_CACHE[name] = {"width": "stretch"}
        elif "use_container_width" in params:
            _STRETCH_CACHE[name] = {"use_container_width": True}
        else:
            _STRETCH_CACHE[name] = {}
    return _STRETCH_CACHE[name]

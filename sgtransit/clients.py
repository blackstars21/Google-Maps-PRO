"""External services: OneMap (routing + search), LTA DataMall, Photon/Nominatim.

Design rules
  * No Streamlit imports — everything here is thread-safe and unit-testable.
  * Every network call is cached in a TTLCache (stale-if-error + negative cache),
    so a flaky API degrades the app gracefully instead of freezing it.
  * Functions raise on failure; the UI layer decides how to present it.
  * With DEMO_MODE on, everything is served from `demo.py` fixtures.
"""

from __future__ import annotations

import threading
import time as _time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import demo
from .cache import TTLCache
from .config import MAX_WALK_M, demo_mode, secret
from .util import in_singapore, parse_coord, parse_dt_sgt, redact, register_token

ONEMAP = "https://www.onemap.gov.sg"
LTA = "https://datamall2.mytransport.sg/ltaodataservice"

_routes_cache = TTLCache()
_places_cache = TTLCache()
_bus_cache = TTLCache()
_alerts_cache = TTLCache()

_session: requests.Session | None = None
_session_lock = threading.Lock()


class OneMapAuthError(RuntimeError):
    pass


# --------------------------------------------------------------------- health
_health = {"lta_ok": None, "lta_err": "", "lta_at": 0.0}


def lta_health() -> dict:
    """{'state': 'demo'|'nokey'|'ok'|'down'|'unknown', 'detail': str}"""
    if demo_mode():
        return {"state": "demo", "detail": "Demo data"}
    if not secret("LTA_ACCOUNT_KEY"):
        return {"state": "nokey", "detail": "LTA_ACCOUNT_KEY is not set"}
    if _health["lta_ok"] is None:
        return {"state": "unknown", "detail": ""}
    return {"state": "ok" if _health["lta_ok"] else "down", "detail": _health["lta_err"]}


def _note_lta(ok: bool, err: str = "") -> None:
    _health.update(lta_ok=ok, lta_err=err, lta_at=_time.time())


# ----------------------------------------------------------------------- http
def http() -> requests.Session:
    global _session
    with _session_lock:
        if _session is None:
            s = requests.Session()
            retry = Retry(
                total=2,
                backoff_factor=0.4,
                backoff_jitter=0.3,  # urllib3 >= 2.0; spreads parallel retries apart
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=frozenset({"GET"}),
                respect_retry_after_header=True,
                raise_on_status=False,  # hand the final response back to our own handling
            )
            s.mount("https://", HTTPAdapter(pool_connections=10, pool_maxsize=20, max_retries=retry))
            s.headers["User-Agent"] = "SGTransit/3.0 (personal journey planner)"
            _session = s
        return _session


# --------------------------------------------------------------------- OneMap
_tok = {"value": None, "exp": 0.0, "fail_at": 0.0, "fail": None}
LOGIN_FAIL_TTL = 30  # after a failed login, don't ask OneMap again for this long (every click re-runs the app)
_tok_lock = threading.Lock()
TOKEN_TTL = 20 * 3600  # fallback when OneMap omits expiry_timestamp (tokens last ~3 days)
TOKEN_SKEW = 3600  # refresh this long before the advertised expiry


def _token_expiry(payload: dict) -> float:
    """Local time at which to stop trusting the token. OneMap sends a unix
    `expiry_timestamp` (sometimes as a string); fall back to a conservative TTL."""
    now = _time.time()
    try:
        exp = float(payload.get("expiry_timestamp"))
    except (TypeError, ValueError):
        return now + TOKEN_TTL
    if exp > 1e11:  # milliseconds
        exp /= 1000
    if exp <= now + 60:  # nonsense / already expired: don't trust it
        return now + TOKEN_TTL
    return exp - TOKEN_SKEW if exp - TOKEN_SKEW > now else now + (exp - now) / 2


def onemap_token(force: bool = False) -> str:
    if demo_mode():
        return "demo"
    with _tok_lock:
        if not force and _tok["value"] and _time.time() < _tok["exp"]:
            return _tok["value"]
        email, password = secret("ONEMAP_EMAIL"), secret("ONEMAP_PASSWORD")
        if not email or not password:
            raise OneMapAuthError("Missing ONEMAP_EMAIL or ONEMAP_PASSWORD (Streamlit secrets or env).")
        if _tok["fail"] and _time.time() - _tok["fail_at"] < LOGIN_FAIL_TTL:
            raise _tok["fail"]
        try:
            r = http().post(f"{ONEMAP}/api/auth/post/getToken", json={"email": email, "password": password}, timeout=10)
            if r.status_code in (400, 401, 403):
                raise OneMapAuthError("OneMap rejected the email/password.")
            r.raise_for_status()
            tok = r.json().get("access_token")
            if not tok:
                raise OneMapAuthError("OneMap returned no access token.")
        except Exception as e:  # noqa: BLE001 - remembered, then re-raised
            _tok.update(fail=e, fail_at=_time.time())
            raise
        _tok.update(value=tok, exp=_token_expiry(r.json()), fail=None)
        register_token(tok)
        return tok


def check_onemap_auth() -> str | None:
    """Return an error message, or None if we can authenticate."""
    try:
        onemap_token()
        return None
    except Exception as e:  # noqa: BLE001
        return f"OneMap authentication failed: {redact(e)}"


def _onemap_get(path: str, params: dict, timeout: float):
    """GET with one transparent token refresh on 401/403."""
    for attempt in (0, 1):
        token = onemap_token(force=attempt == 1)
        r = http().get(f"{ONEMAP}{path}", headers={"Authorization": token}, params=params, timeout=timeout)
        if r.status_code in (401, 403) and attempt == 0:
            continue
        if r.status_code in (401, 403):
            raise OneMapAuthError("OneMap token was rejected.")
        r.raise_for_status()
        return r.json()
    raise OneMapAuthError("OneMap token was rejected.")  # pragma: no cover


def _search_places_uncached(q: str) -> list[dict]:
    results, seen = [], set()

    def add(item):
        try:
            key = (
                item["SEARCHVAL"].lower().strip(),
                round(float(item["LATITUDE"]), 3),
                round(float(item["LONGITUDE"]), 3),
            )
        except (TypeError, ValueError, AttributeError, KeyError):
            return
        if not in_singapore(float(item["LATITUDE"]), float(item["LONGITUDE"])):
            return  # offshore / wrong-country geocoder hit: never offer it as a trip end
        if key not in seen:
            seen.add(key)
            results.append(item)

    try:
        data = _onemap_get(
            "/api/common/elastic/search", {"searchVal": q, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1}, 8
        )
        for r in data.get("results", [])[:6]:
            add(
                {
                    "SEARCHVAL": r.get("SEARCHVAL", ""),
                    "POSTAL": r.get("POSTAL", "NIL"),
                    "LATITUDE": r.get("LATITUDE", ""),
                    "LONGITUDE": r.get("LONGITUDE", ""),
                    "SOURCE": "OneMap",
                }
            )
    except Exception:  # noqa: BLE001 - fall through to the free geocoders
        pass

    if len(results) < 4:  # Photon (OSM) — good for businesses, malls, landmarks
        try:
            resp = http().get(
                "https://photon.komoot.io/api/",
                params={"q": q, "lat": 1.3521, "lon": 103.8198, "bbox": "103.6,1.15,104.1,1.48", "limit": 6},
                timeout=6,
            )
            resp.raise_for_status()
            for feat in resp.json().get("features", []):
                coords = (feat.get("geometry") or {}).get("coordinates", [])
                props = feat.get("properties", {})
                if len(coords) < 2:
                    continue
                lon, lat = float(coords[0]), float(coords[1])
                if not in_singapore(lat, lon):
                    continue
                name = props.get("name") or props.get("street") or ""
                if not name:
                    continue
                street = props.get("street", "")
                label = f"{name} · {street}" if street and street.lower() not in name.lower() else name
                add(
                    {
                        "SEARCHVAL": label,
                        "POSTAL": props.get("postcode") or "OSM",
                        "LATITUDE": str(lat),
                        "LONGITUDE": str(lon),
                        "SOURCE": "OSM",
                    }
                )
        except Exception:  # noqa: BLE001
            pass

    if not results:  # last resort
        try:
            resp = http().get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": q, "format": "json", "countrycodes": "sg", "limit": 5},
                timeout=6,
            )
            resp.raise_for_status()
            for item in resp.json():
                parts = [p.strip() for p in item.get("display_name", "").split(",")[:2]]
                add(
                    {
                        "SEARCHVAL": " · ".join(parts),
                        "POSTAL": "OSM",
                        "LATITUDE": str(item["lat"]),
                        "LONGITUDE": str(item["lon"]),
                        "SOURCE": "OSM",
                    }
                )
        except Exception:  # noqa: BLE001
            pass
    return results[:8]


def search_places(query: str) -> list[dict]:
    q = (query or "").strip()
    if not q:
        return []
    pt = parse_coord(q)
    if pt:
        lat, lon = pt
        return [
            {
                "SEARCHVAL": f"Pinned location ({lat:.5f}, {lon:.5f})",
                "POSTAL": "GPS",
                "LATITUDE": str(lat),
                "LONGITUDE": str(lon),
                "SOURCE": "GPS",
            }
        ]
    if demo_mode():
        return demo.places(q)
    try:
        val, _ = _places_cache.call(q.lower(), lambda: _search_places_uncached(q), ttl=600, neg_ttl=5)
        return val
    except Exception:  # noqa: BLE001
        return []


RAIN_MAX_WALK_TIERS = (400, 150)  # rain mode: also ask for routes that barely walk


def _transit_signature(itin: dict) -> tuple:
    """Identity of an itinerary for de-duplication. Includes where each ride starts
    and ends: 'DTL to Jalan Besar + walk' and 'DTL all the way to Rochor' share the
    same line but are different journeys (walks themselves are ignored)."""
    sig = []
    for lg in itin.get("legs", []):
        if str(lg.get("mode", "")).upper() == "WALK":
            continue
        sig.append(
            (
                lg.get("mode"),
                lg.get("routeShortName") or lg.get("route") or "",
                str((lg.get("from") or {}).get("name", "")).lower(),
                str((lg.get("to") or {}).get("name", "")).lower(),
            )
        )
    return tuple(sig)


def _routes_uncached(start_ll, end_ll, date_str, time_str, arrive_by, rain=False):
    def query(pt_mode, max_walk=MAX_WALK_M):
        params = {
            "start": start_ll,
            "end": end_ll,
            "routeType": "pt",
            "date": date_str,
            "time": time_str,
            "mode": pt_mode,
            "maxWalkDistance": str(max_walk),
            "numItineraries": "3",
        }
        if arrive_by:
            params["arriveBy"] = "true"
        data = _onemap_get("/api/public/routingsvc/route", params, 15)
        return data.get("plan", {}).get("itineraries", [])

    batches, errors = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [pool.submit(query, m) for m in ("TRANSIT", "RAIL", "BUS")]
        if rain:  # tight walk limit forces OneMap to stay on the train/bus longer
            jobs += [pool.submit(query, m, w) for w in RAIN_MAX_WALK_TIERS for m in ("TRANSIT", "RAIL")]
        for f in jobs:
            try:
                batches.append(f.result())
            except Exception as e:  # noqa: BLE001
                errors.append(e)
    if errors and not any(batches):
        raise errors[0]

    combined, seen = [], set()
    for itins in batches:
        for itin in itins:
            sig = _transit_signature(itin)
            if sig not in seen:
                seen.add(sig)
                combined.append(itin)
    return combined


def fetch_routes(start_ll, end_ll, ref_dt: datetime, arrive_by: bool, *, fresh: bool = False, rain: bool = False):
    """Raw OneMap itineraries (3 queries in parallel, de-duplicated)."""
    date_str, time_str = ref_dt.strftime("%m-%d-%Y"), ref_dt.strftime("%H:%M:00")
    if demo_mode():
        return demo.routes(start_ll, end_ll, ref_dt, arrive_by)
    key = (start_ll, end_ll, date_str, time_str, arrive_by, rain)
    if fresh:
        _routes_cache.clear(key)
    val, _ = _routes_cache.call(
        key,
        lambda: _routes_uncached(start_ll, end_ll, date_str, time_str, arrive_by, rain),
        ttl=120,
        stale_ttl=0,
        neg_ttl=5,
    )
    return val


# ------------------------------------------------------------------------ LTA
def _lta_headers():
    return {"AccountKey": secret("LTA_ACCOUNT_KEY"), "accept": "application/json"}


def _bus_stop_uncached(stop_code: str) -> dict[str, list[dict]]:
    if not secret("LTA_ACCOUNT_KEY"):
        raise RuntimeError("Missing LTA_ACCOUNT_KEY (Streamlit secrets or env).")
    r = http().get(f"{LTA}/v3/BusArrival", headers=_lta_headers(), params={"BusStopCode": stop_code}, timeout=6)
    r.raise_for_status()
    out = {}
    for svc in r.json().get("Services", []):
        svc_no = str(svc.get("ServiceNo", "")).strip()
        arrivals = []
        for slot in ("NextBus", "NextBus2", "NextBus3"):
            bus = svc.get(slot) or {}
            eta_str = bus.get("EstimatedArrival", "")
            if not eta_str:
                continue
            try:
                eta = parse_dt_sgt(eta_str)
            except ValueError:
                continue
            arrivals.append(
                {
                    "eta": eta,
                    "load": bus.get("Load", ""),
                    "type": bus.get("Type", ""),
                    "wab": bus.get("Feature", "") == "WAB",
                }
            )
        if svc_no and arrivals:
            arrivals.sort(key=lambda x: x["eta"])
            out[svc_no] = arrivals
    return out


def bus_stop(stop_code) -> tuple[dict | None, str | None]:
    """All live arrivals at a stop: ({service: [arrivals]}, error)."""
    code = str(stop_code or "").strip()
    if not code:
        return None, "No bus stop code."
    if demo_mode():
        return demo.bus_stop(code), None
    try:
        val, meta = _bus_cache.call(code, lambda: _bus_stop_uncached(code), ttl=25, stale_ttl=120, neg_ttl=15)
        _note_lta(True)
        return val, None
    except Exception as e:  # noqa: BLE001
        _note_lta(False, redact(e))
        return None, f"LTA DataMall error: {redact(e)}"


def bus_service(stop_code, service_no) -> tuple[list[dict] | None, str | None]:
    stop_map, err = bus_stop(stop_code)
    if stop_map is None:
        return None, err
    return stop_map.get(str(service_no).strip(), []), None


def prefetch_bus_stops(codes) -> None:
    """Warm the cache for many stops in parallel (best effort)."""
    codes = sorted({str(c).strip() for c in codes if c})
    if not codes or demo_mode() or not secret("LTA_ACCOUNT_KEY"):
        return
    with ThreadPoolExecutor(max_workers=min(6, len(codes))) as pool:
        list(pool.map(bus_stop, codes))


def clear_bus_cache() -> None:
    _bus_cache.clear()


def _alerts_uncached():
    r = http().get(f"{LTA}/TrainServiceAlerts", headers=_lta_headers(), timeout=5)
    r.raise_for_status()
    val = r.json().get("value", {}) or {}
    msgs = [m.get("Content", "") for m in (val.get("Message") or []) if m.get("Content")]
    segs = []
    if val.get("Status") == 2:  # 1 = normal, 2 = disrupted
        for seg in val.get("AffectedSegments") or []:
            segs.append(
                {
                    "line": str(seg.get("Line", "")).upper()[:2],
                    "direction": seg.get("Direction", ""),
                    "stations": seg.get("Stations", ""),
                    "shuttle": seg.get("FreeMRTShuttle", "") or seg.get("FreePublicBus", ""),
                }
            )
    return segs, msgs


def train_alerts() -> tuple[list[dict], list[str]]:
    """(affected_segments, advisory_messages). Never raises."""
    if demo_mode():
        return demo.alerts()
    if not secret("LTA_ACCOUNT_KEY"):
        return [], []
    try:
        val, _ = _alerts_cache.call("alerts", _alerts_uncached, ttl=180, stale_ttl=600, neg_ttl=30)
        return val
    except Exception:  # noqa: BLE001
        return [], []

"""Bundled fixtures for DEMO_MODE (no API keys, no network).

Produces OneMap-shaped itineraries so the *real* parsing/engine/UI code runs
end-to-end. Handy for design work, screenshots and CI smoke tests.
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta

from .config import SGT

PLACES = [
    ("Tampines MRT", "529510", 1.35440, 103.94530),
    ("Tampines Mall", "529510", 1.35260, 103.94520),
    ("Raffles Place MRT", "048616", 1.28400, 103.85150),
    ("Orchard MRT", "238858", 1.30400, 103.83200),
    ("Changi Airport T3", "819663", 1.35690, 103.98690),
    ("Marina Bay Sands", "018956", 1.28340, 103.86080),
    ("National University of Singapore", "119077", 1.29660, 103.77640),
    ("Jurong East MRT", "609731", 1.33330, 103.74220),
    ("Bishan MRT", "579837", 1.35100, 103.84830),
    ("Singapore General Hospital", "169608", 1.27940, 103.83490),
]
FAVOURITES = {"Home": "1.3526,103.9452", "Work": "1.2840,103.8515"}

_EW = [
    "Tampines",
    "Simei",
    "Tanah Merah",
    "Bedok",
    "Kembangan",
    "Eunos",
    "Paya Lebar",
    "Aljunied",
    "Kallang",
    "Lavender",
    "Bugis",
    "City Hall",
    "Raffles Place",
]


def places(q: str) -> list[dict]:
    ql = q.lower()
    return [
        {"SEARCHVAL": n, "POSTAL": p, "LATITUDE": str(la), "LONGITUDE": str(lo), "SOURCE": "OneMap"}
        for n, p, la, lo in PLACES
        if ql in n.lower()
    ][:6]


def encode_polyline(points: list[tuple[float, float]]) -> str:
    out, plat, plng = [], 0, 0
    for lat, lng in points:
        la, ln = round(lat * 1e5), round(lng * 1e5)
        for v in (la - plat, ln - plng):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plng = la, ln
    return "".join(out)


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def routes(start_ll: str, end_ll: str, ref_dt: datetime, arrive_by: bool) -> list[dict]:
    s = tuple(map(float, start_ll.split(",")))
    e = tuple(map(float, end_ll.split(",")))
    rng = random.Random(hashlib.md5(f"{start_ll}{end_ll}".encode()).hexdigest())
    t0 = ref_dt - timedelta(minutes=35 if arrive_by else 0)

    def build(spec, fare):
        cursor, legs = t0, []
        walk_total = 0
        for item in spec:
            kind = item["kind"]
            cursor += timedelta(minutes=item.get("wait", 0))
            t_from, t_to = item["a"], item["b"]
            p_from, p_to = _lerp(s, e, t_from), _lerp(s, e, t_to)
            dur = item["min"]
            leg = {
                "mode": kind,
                "duration": dur * 60,
                "distance": item.get("dist", dur * 330),
                "startTime": _ms(cursor),
                "endTime": _ms(cursor + timedelta(minutes=dur)),
                "from": {
                    "name": item.get("from", "Origin"),
                    "lat": p_from[0],
                    "lon": p_from[1],
                    "stopCode": item.get("from_code", ""),
                },
                "to": {
                    "name": item.get("to", "Destination"),
                    "lat": p_to[0],
                    "lon": p_to[1],
                    "stopCode": item.get("to_code", ""),
                },
                "routeShortName": item.get("route", ""),
            }
            n = max(2, len(item.get("via", [])) + 2)
            wiggle = [(*_lerp(p_from, p_to, i / (n - 1)),) for i in range(n)]
            wiggle = [
                (la + (0.0006 if 0 < i < n - 1 else 0) * rng.choice((-1, 1)), lo) for i, (la, lo) in enumerate(wiggle)
            ]
            leg["legGeometry"] = {"points": encode_polyline(wiggle)}
            if item.get("via"):
                span = dur * 60 * 1000
                leg["intermediateStops"] = [
                    {"name": v, "stopCode": "", "arrival": _ms(cursor) + int(span * (i + 1) / (len(item["via"]) + 1))}
                    for i, v in enumerate(item["via"])
                ]
            if kind == "WALK":
                walk_total += leg["distance"]
            legs.append(leg)
            cursor += timedelta(minutes=dur)
        return {
            "duration": int((cursor - t0).total_seconds()),
            "startTime": _ms(t0),
            "endTime": _ms(cursor),
            "walkDistance": walk_total,
            "fare": fare,
            "legs": legs,
        }

    ew = lambda a, b: _EW[a : b + 1]  # noqa: E731
    return [
        build(
            [
                {"kind": "WALK", "a": 0.0, "b": 0.03, "min": 6, "dist": 410, "to": "TAMPINES MRT STATION"},
                {
                    "kind": "SUBWAY",
                    "a": 0.03,
                    "b": 0.97,
                    "min": 27,
                    "wait": 3,
                    "route": "EW",
                    "from": "TAMPINES MRT STATION",
                    "to": "RAFFLES PLACE MRT STATION",
                    "via": [n.upper() + " MRT STATION" for n in ew(1, 11)],
                },
                {"kind": "WALK", "a": 0.97, "b": 1.0, "min": 5, "dist": 360, "from": "RAFFLES PLACE MRT STATION"},
            ],
            "2.03",
        ),
        build(
            [
                {"kind": "WALK", "a": 0.0, "b": 0.02, "min": 4, "dist": 290, "to": "OPP TAMPINES MALL"},
                {
                    "kind": "BUS",
                    "a": 0.02,
                    "b": 0.97,
                    "min": 41,
                    "wait": 5,
                    "route": "518",
                    "from": "OPP TAMPINES MALL",
                    "from_code": "76059",
                    "to": "RAFFLES PL",
                    "to_code": "03211",
                    "via": ["BLK 893", "TAMPINES INT", "AFT KALLANG BAHRU", "BEF ESPLANADE DR", "SUNTEC CITY"],
                },
                {"kind": "WALK", "a": 0.97, "b": 1.0, "min": 4, "dist": 280, "from": "RAFFLES PL"},
            ],
            "1.52",
        ),
        build(
            [
                {"kind": "WALK", "a": 0.0, "b": 0.02, "min": 3, "dist": 240, "to": "TAMPINES AVE 5"},
                {
                    "kind": "BUS",
                    "a": 0.02,
                    "b": 0.45,
                    "min": 16,
                    "wait": 4,
                    "route": "21",
                    "from": "TAMPINES AVE 5",
                    "from_code": "76069",
                    "to": "PAYA LEBAR STN",
                    "to_code": "81111",
                    "via": ["BLK 10", "TAMPINES INT", "BEF PIE", "AFT AIRPORT RD"],
                },
                {"kind": "WALK", "a": 0.45, "b": 0.46, "min": 3, "dist": 170, "to": "PAYA LEBAR MRT STATION"},
                {
                    "kind": "SUBWAY",
                    "a": 0.46,
                    "b": 0.97,
                    "min": 13,
                    "wait": 2,
                    "route": "EW",
                    "from": "PAYA LEBAR MRT STATION",
                    "to": "RAFFLES PLACE MRT STATION",
                    "via": [n.upper() + " MRT STATION" for n in ew(7, 11)],
                },
                {"kind": "WALK", "a": 0.97, "b": 1.0, "min": 5, "dist": 360, "from": "RAFFLES PLACE MRT STATION"},
            ],
            "2.11",
        ),
    ]


def bus_stop(code: str) -> dict[str, list[dict]]:
    """Deterministic-but-moving fake arrivals for every service in the demo routes."""
    now = datetime.now(SGT)
    seed = int(hashlib.md5(code.encode()).hexdigest()[:6], 16)
    out = {}
    for i, svc in enumerate(("518", "21", "12", "67")):
        base = 2 + (seed + i * 5) % 9
        gap = 9 + (seed + i) % 5
        out[svc] = [
            {
                "eta": now + timedelta(minutes=base + gap * k, seconds=17 * k),
                "load": ("SEA", "SDA", "LSD")[(seed + k + i) % 3],
                "type": ("SD", "DD")[(seed + i) % 2],
                "wab": k % 2 == 0,
            }
            for k in range(3)
        ]
    return out


def alerts():
    return [], []

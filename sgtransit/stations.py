"""Static Singapore transit data + name cleaning.

Station buffers are minutes from street to platform (and back) by depth /
complexity tier. They are heuristics — tune them to your own experience.
"""

from __future__ import annotations

import re

_MRT_TIERS = {
    1: [
        "jurong east",
        "bukit batok",
        "bukit gombak",
        "choa chu kang",
        "yew tee",
        "kranji",
        "marsiling",
        "admiralty",
        "sembawang",
        "canberra",
        "yishun",
        "khatib",
        "yio chu kang",
        "ang mo kio",
        "pasir ris",
        "simei",
        "tanah merah",
        "bedok",
        "kembangan",
        "eunos",
        "aljunied",
        "kallang",
        "redhill",
        "queenstown",
        "commonwealth",
        "dover",
        "clementi",
        "chinese garden",
        "lakeside",
        "boon lay",
        "pioneer",
        "joo koon",
        "gul circle",
        "tuas crescent",
        "tuas west road",
        "tuas link",
    ],
    2: [
        "bishan",
        "braddell",
        "toa payoh",
        "novena",
        "somerset",
        "city hall",
        "raffles place",
        "marina south pier",
        "paya lebar",
        "lavender",
        "tanjong pagar",
        "tiong bahru",
        "buona vista",
        "expo",
        "clarke quay",
        "farrer park",
        "boon keng",
        "potong pasir",
        "woodleigh",
        "kovan",
        "hougang",
        "buangkok",
        "sengkang",
        "punggol",
        "punggol coast",
        "nicoll highway",
        "stadium",
        "mountbatten",
        "dakota",
        "tai seng",
        "bartley",
        "lorong chuan",
        "marymount",
        "farrer road",
        "holland village",
        "one-north",
        "kent ridge",
        "haw par villa",
        "pasir panjang",
        "labrador park",
        "telok blangah",
        "keppel",
        "telok ayer",
        "jalan besar",
        "bendemeer",
        "geylang bahru",
        "mattar",
        "ubi",
        "kaki bukit",
        "bedok north",
        "bedok reservoir",
        "tampines west",
        "tampines east",
        "upper changi",
        "xilin",
        "woodlands north",
        "woodlands",
        "woodlands south",
        "springleaf",
        "lentor",
        "mayflower",
        "upper thomson",
        "tanjong rhu",
        "katong park",
        "tanjong katong",
        "marine parade",
        "marine terrace",
        "siglap",
        "bayshore",
        "bedok south",
    ],
    3: [
        "newton",
        "marina bay",
        "tampines",
        "bugis",
        "changi airport",
        "harbourfront",
        "little india",
        "serangoon",
        "esplanade",
        "macpherson",
        "caldecott",
        "botanic gardens",
        "cantonment",
        "prince edward road",
        "bayfront",
        "bukit panjang",
        "cashew",
        "hillview",
        "hume",
        "beauty world",
        "king albert park",
        "sixth avenue",
        "tan kah kee",
        "stevens",
        "rochor",
        "downtown",
        "fort canning",
        "sungei bedok",
        "bright hill",
        "napier",
        "orchard boulevard",
        "great world",
        "havelock",
        "maxwell",
        "shenton way",
        "gardens by the bay",
    ],
    4: [
        "bencoolen",
        "promenade",
        "bras basah",
        "chinatown",
        "dhoby ghaut",
        "outram park",
        "orchard",
    ],
}
STATION_BUFFERS = {f"{stn} mrt": mins for mins, names in _MRT_TIERS.items() for stn in names}

# Same-station line changes (minutes), keyed by cleaned station name.
STATION_INTERCHANGE_BUFFERS = {
    "city hall mrt": 1,
    "raffles place mrt": 1,
    "bayfront mrt": 1,
    "tanah merah mrt": 1,
    "jurong east mrt": 2,
    "bishan mrt": 3,
    "paya lebar mrt": 3,
    "buona vista mrt": 3,
    "harbourfront mrt": 3,
    "little india mrt": 3,
    "stevens mrt": 3,
    "macpherson mrt": 3,
    "caldecott mrt": 3,
    "expo mrt": 3,
    "sungei bedok mrt": 3,
    "woodlands mrt": 3,
    "promenade mrt": 3,
    "botanic gardens mrt": 4,
    "bugis mrt": 4,
    "chinatown mrt": 4,
    "marina bay mrt": 4,
    "newton mrt": 4,
    "orchard mrt": 4,
    "serangoon mrt": 4,
    "bukit panjang mrt": 4,
    "dhoby ghaut mrt": 5,
    "outram park mrt": 5,
    "tampines mrt": 5,
}

PRESERVE_UPPER = {
    "MRT",
    "LRT",
    "SUTD",
    "NUS",
    "NTU",
    "SMU",
    "SIT",
    "SUSS",
    "ITE",
    "SGH",
    "NUH",
    "KKH",
    "TTSH",
    "CGH",
    "KTPH",
    "SKH",
    "NTFGH",
    "CBD",
    "SAF",
    "SAFRA",
    "CMPB",
    "HDB",
    "URA",
    "LTA",
    "ICA",
    "CPF",
    "AMK",
    "CCK",
    "JE",
    "BKE",
    "PIE",
    "ECP",
    "AYE",
    "CTE",
    "SLE",
    "TPE",
    "HQ",
    "II",
    "III",
    "IV",
    "V2",
    "BLK",
}

# mode → UI metadata. `color` is the base colour; rail legs use the line colour.
MODE_STYLE = {
    "WALK": {"icon": "🚶", "color": "#BE185D", "name": "Walk"},
    "BIKE": {"icon": "🚲", "color": "#0F8A7E", "name": "Cycle"},
    "BUS": {"icon": "🚌", "color": "#C2650A", "name": "Bus"},
    "SUBWAY": {"icon": "🚇", "color": "#2563EB", "name": "MRT"},
    "TRAM": {"icon": "🚊", "color": "#7C3AED", "name": "LRT"},
}
RAIL = ("SUBWAY", "TRAM")
TRANSIT = ("BUS", "SUBWAY", "TRAM")

# Official-ish line colours, keyed by the two-letter line code.
MRT_LINE_COLORS = {
    "NS": "#D42E12",
    "EW": "#009645",
    "CG": "#009645",
    "NE": "#9900AA",
    "CC": "#FA9E0D",
    "CE": "#FA9E0D",
    "DT": "#005EC4",
    "TE": "#9D5B25",
    "BP": "#748477",
    "SK": "#748477",
    "PG": "#748477",
    # Jurong Region Line (teal; opens in stages from mid-2028). OneMap may name it JRL or use JS/JE/JW codes.
    "JR": "#0099AA",
    "JS": "#0099AA",
    "JE": "#0099AA",
    "JW": "#0099AA",
}

LINE_NAMES = {
    "NS": "North South Line",
    "EW": "East West Line",
    "CG": "East West Line (Changi Airport)",
    "NE": "North East Line",
    "CC": "Circle Line",
    "CE": "Circle Line (Marina Bay)",
    "DT": "Downtown Line",
    "TE": "Thomson-East Coast Line",
    "BP": "Bukit Panjang LRT",
    "SK": "Sengkang LRT",
    "PG": "Punggol LRT",
    "JR": "Jurong Region Line",
    "JS": "Jurong Region Line",
    "JE": "Jurong Region Line",
    "JW": "Jurong Region Line",
}

LOAD_LABELS = {"SEA": "🟢 Seats", "SDA": "🟡 Standing", "LSD": "🔴 Crowded"}
BUS_TYPES = {"SD": "Single deck", "DD": "Double deck", "BD": "Bendy"}


def clean_stop_name(raw_name) -> str:
    if not raw_name:
        return ""
    s = str(raw_name).strip()
    if s.upper() in ("ORIGIN", "DESTINATION"):
        return s.title()
    s_upper = s.upper()
    if s_upper.endswith(" MRT STATION"):
        return s[: -len(" MRT STATION")].title() + " MRT"
    if s_upper.endswith(" LRT STATION"):
        return s[: -len(" LRT STATION")].title() + " LRT"
    tokens = []
    for tok in s.split():
        bare = re.sub(r"[^A-Za-z0-9]", "", tok).upper()
        tokens.append(tok.upper() if bare in PRESERVE_UPPER else tok.title())
    return " ".join(tokens)


_CODE_SUFFIX = re.compile(r"\s*\([A-Za-z]{1,3}\d{1,3}[A-Za-z]?(?:\s*[/,]\s*[A-Za-z]{1,3}\d{1,3}[A-Za-z]?)*\)\s*$")


def station_key(name) -> str:
    """Lookup key for the buffer tables: lower-case, no trailing station codes like
    '(EW1/DT32)', and a bare ' station' suffix folded into 'mrt'/'lrt'."""
    key = _CODE_SUFFIX.sub("", str(name or "")).lower().strip()
    return re.sub(r"\s+(mrt|lrt)\s+station$", r" \1", key)


def lookup_station_buffer(cleaned_name: str, mode: str) -> int:
    key = station_key(cleaned_name)
    if key in STATION_BUFFERS:
        return STATION_BUFFERS[key]
    return 1 if mode == "TRAM" or key.endswith(" lrt") else 2


def line_code(route_code) -> str:
    """'NSL', 'ns', 'NS12' → 'NS'."""
    return "".join(ch for ch in str(route_code).upper() if ch.isalpha())[:2]


def get_line_color(route_code, default_color: str) -> str:
    return MRT_LINE_COLORS.get(line_code(route_code), default_color)


def _rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def contrast_ratio(fg: tuple, bg: tuple) -> float:
    """WCAG 2.x contrast ratio between two RGB triples (0-255)."""

    def lum(c):
        r, g, b = (v / 255 for v in c)
        r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (r, g, b))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def badge_colors(line_hex: str) -> tuple[str, str]:
    """(background, text) for a line badge that meets WCAG AA (4.5:1).

    White text on the official colour when that passes; otherwise the colour is
    darkened by up to 15% (EW green, LRT grey); failing that, near-black text
    (CC / CE orange)."""
    base = _rgb(line_hex)
    for k in range(0, 16):
        bg = tuple(round(v * (1 - k / 100)) for v in base)
        if contrast_ratio((255, 255, 255), bg) >= 4.5:
            return "#{:02X}{:02X}{:02X}".format(*bg), "#FFFFFF"
    return line_hex, "#111111"

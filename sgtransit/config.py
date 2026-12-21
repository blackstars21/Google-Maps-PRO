"""Constants, defaults and secret access. No Streamlit import at module load."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import timedelta
from zoneinfo import ZoneInfo

SGT = ZoneInfo("Asia/Singapore")

LIVE_WINDOW = timedelta(minutes=45)  # live LTA data is only meaningful near "now"
AUTO_REFRESH_SECONDS = 30
SNAPSHOT_DIR = os.path.join(tempfile.gettempdir(), "sg_transit")
SNAPSHOT_MAX_AGE = timedelta(hours=12)
MAX_OPTIONS = 3  # route cards shown
MAX_CANDIDATES = 8  # routes kept so changing a setting can bring a dropped route back
MAX_WALK_M = 2500
TRANSFER_PREF_MAX_MIN = 7.5  # a preferred transfer type can outweigh at most 7 min of extra travel
RAIN_WALK_WEIGHT = 3.0  # extra ranking cost per minute walked outdoors in rain mode

# Singapore bounding box (lat_min, lat_max, lon_min, lon_max). Used to reject
# garbage coordinates from URLs / typed pins before they reach an API.
SG_BBOX = (1.15, 1.48, 103.6, 104.1)

COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
SID_RE = re.compile(r"[a-f0-9]{8,32}")  # use fullmatch ($ would accept a trailing newline)

# Sliders / toggles the user can tune. These live in session state under the same keys.
DEFAULTS = {
    "walk_speed": 1.10,  # 1.0 = OneMap's pace; >1 = you walk faster
    "bike_speed": 12.5,  # km/h average on pavement
    "bike_lock_min": 2,  # unlock + lock overhead
    "use_station_buffers": True,
    "extra_buffer": 0,  # personal safety buffer, minutes
    "hassle_weight": 1.0,  # ranking only; never added to displayed times
    "transfer_pref": "none",  # ranking only: "none" | "mrt_mrt" | "mrt_bus"
    "rain_mode": False,  # rank routes by minutes spent walking in the open
}


def secret(key: str, default: str = "") -> str:
    """Environment variable first (CI, Docker, local), then Streamlit secrets."""
    val = os.environ.get(key)
    if val:
        return val
    try:
        import streamlit as st

        return st.secrets.get(key, default)
    except Exception:  # no secrets file at all
        return default


def demo_mode() -> bool:
    """Run with bundled fixtures — no API keys, no network. For design work & previews."""
    return str(secret("DEMO_MODE", "")).strip().lower() in {"1", "true", "yes", "on"}


# A faster search still holds the loading screen this long, so it never just flickers past.
LOADING_MIN_SECONDS = 0.9

# The place lookup under From/To shows 'Finding place…' at least this long, so the swap to the real name is felt, not a flash.
PLACE_MIN_SECONDS = 0.7

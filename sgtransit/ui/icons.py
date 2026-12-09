"""A small, consistent inline-SVG icon set (24px grid, 2px round strokes).

Emoji render differently on every OS; these look identical everywhere and take
the surrounding text colour via `currentColor`.
"""

from __future__ import annotations

_PATHS = {
    "walk": '<circle cx="13" cy="4.2" r="1.8"/><path d="M12 8.2 10.6 13.4l3 3.1.6 4.5M10.6 13.4 8.6 21M9.2 10.6l2.8-2.4 3 1.6 1.8 3.2"/>',
    "bike": '<circle cx="6" cy="16" r="3.6"/><circle cx="18" cy="16" r="3.6"/><path d="M6 16l5.5 0 4-7.5M11.5 16 9.5 8.5M8 8.5h3M13.5 8.5h3.5L18 16"/>',
    "bus": '<rect x="4" y="3" width="16" height="14.5" rx="3"/><path d="M4 11h16M7 21v-3.2M17 21v-3.2"/><circle cx="8" cy="14.3" r=".7" fill="currentColor"/><circle cx="16" cy="14.3" r=".7" fill="currentColor"/>',
    "train": '<rect x="5" y="2.5" width="14" height="15.5" rx="3.5"/><rect x="8" y="6" width="8" height="5" rx="1"/><circle cx="9" cy="14.5" r=".8" fill="currentColor"/><circle cx="15" cy="14.5" r=".8" fill="currentColor"/><path d="M8 21.5l2-3.5M16 21.5l-2-3.5"/>',
    "tram": '<rect x="5" y="4.5" width="14" height="13.5" rx="3.5"/><rect x="8" y="8" width="8" height="4" rx="1"/><circle cx="9" cy="15" r=".8" fill="currentColor"/><circle cx="15" cy="15" r=".8" fill="currentColor"/><path d="M8 21.5l2-3.5M16 21.5l-2-3.5M9 2h6M12 2v2.5"/>',
    "transfer": '<path d="M4 8h15m-3.5-3.5L19 8l-3.5 3.5M20 16H5m3.5-3.5L5 16l3.5 3.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.2 2"/>',
    "down": '<path d="M12 4v14m-5.5-5.5L12 18l5.5-5.5"/>',
    "up": '<path d="M12 20V6m-5.5 5.5L12 6l5.5 5.5"/>',
    "shield": '<path d="M12 3l8 3v6c0 4.8-3.4 7.9-8 9-4.6-1.1-8-4.2-8-9V6z"/>',
    "flag": '<path d="M5 21V4M5 4.5h11.5L14 8.5l2.5 4H5"/>',
    "pin": '<path d="M12 21.5s-6.5-6-6.5-11.2a6.5 6.5 0 0 1 13 0c0 5.2-6.5 11.2-6.5 11.2z"/><circle cx="12" cy="10.2" r="2.3"/>',
    "alert": '<path d="M12 3.5 22 20.5H2z"/><path d="M12 10v4.5M12 17.6v.1"/>',
    "wallet": '<rect x="3" y="6" width="18" height="13" rx="3"/><path d="M3 10h18M16 14.5h2"/>',
    "route": '<circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="6" r="2.2"/><path d="M8.2 18H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h6.8"/>',
}


def icon(name: str, size: int = 16, cls: str = "") -> str:
    body = _PATHS.get(name, "")
    return (
        f'<svg class="ic {cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true" focusable="false">{body}</svg>'
    )


MODE_ICON = {"WALK": "walk", "BIKE": "bike", "BUS": "bus", "SUBWAY": "train", "TRAM": "tram"}

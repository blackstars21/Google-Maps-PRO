"""Static WCAG 2.x AA checks for every colour token the UI uses (text >= 4.5:1).

Streamlit's own light/dark surfaces are #FFFFFF / #0E1117 with text #31333F / #FAFAFA.
Our neutrals are translucent greys, so we composite them the way a browser does.
"""

import re

import pytest

from sgtransit.stations import MODE_STYLE, MRT_LINE_COLORS, badge_colors, contrast_ratio
from sgtransit.ui.styles import CSS

THEMES = {
    "light": {"page": (255, 255, 255), "text": (49, 51, 63)},
    "dark": {"page": (14, 17, 23), "text": (250, 250, 250)},
}
GREY = (128, 128, 128)
AA = 4.5


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def over(fg, bg, a):
    return tuple(f * a + b * (1 - a) for f, b in zip(fg, bg, strict=True))


def css_var(name, dark=False):
    """Value of a :root custom property (dark = the prefers-color-scheme:dark override)."""
    if dark:
        m = re.search(r"prefers-color-scheme:dark\)\{ :root\{([^}]*)\}", CSS)
        found = re.search(rf"{re.escape(name)}:(#[0-9A-Fa-f]{{6}})", m.group(1)) if m else None
        if found:
            return found.group(1)
    return re.search(rf"{re.escape(name)}:(#[0-9A-Fa-f]{{6}})", CSS).group(1)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("token", ["--ok-t", "--warn-t", "--bad-t"])
def test_status_text_colours_pass_on_their_tints(theme, token):
    page = THEMES[theme]["page"]
    surface = over(GREY, page, 0.07)
    fg = hexrgb(css_var(token, dark=theme == "dark"))
    tints = {"--ok-t": (22, 163, 74), "--warn-t": (217, 119, 6), "--bad-t": (220, 38, 38)}[token]
    for base in (page, surface):
        for alpha in (0, 0.10, 0.12):
            bg = over(tints, base, alpha)
            assert contrast_ratio(fg, bg) >= AA, (theme, token, alpha)


@pytest.mark.parametrize("theme", THEMES)
def test_muted_text_opacity_floor(theme):
    """Every text rule that dims with `opacity` must stay >= 0.76 (4.5:1 on grey surfaces, light & dark)."""
    page, text = THEMES[theme]["page"], THEMES[theme]["text"]
    floor = min(float(m) for m in re.findall(r"opacity:(\.\d+)", CSS) if float(m) >= 0.5)
    non_text = {".tl-dot-sm"}  # decorative dot, 0.8
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*opacity:\.\d+[^{}]*)\}", CSS):
        if sel.strip() in non_text:
            continue
        a = float(re.search(r"opacity:(\.\d+)", body).group(1))
        assert a >= 0.76, f"{sel.strip()} opacity {a}"
    for surface in (page, over(GREY, page, 0.12)):
        assert contrast_ratio(over(text, surface, floor), surface) >= AA


@pytest.mark.parametrize("code,colour", MRT_LINE_COLORS.items())
def test_line_badges_meet_aa(code, colour):
    bg, fg = badge_colors(colour)
    assert contrast_ratio(hexrgb(fg), hexrgb(bg)) >= AA, code


def test_badge_stays_close_to_the_official_colour():
    """Darkening is a last resort: never more than 15% from the official hue."""
    for colour in MRT_LINE_COLORS.values():
        bg, fg = badge_colors(colour)
        if fg == "#FFFFFF":
            assert all(b >= round(o * 0.85) for b, o in zip(hexrgb(bg), hexrgb(colour), strict=True))


@pytest.mark.parametrize("theme", THEMES)
def test_mode_badges_pass(theme):
    """.mode-badge text = colour-mixed toward black (light) / white (dark) over a 12% tint of the mode colour."""
    m = re.search(r"\.mode-badge\{[^}]*color:color-mix\(in srgb,var\(--c\) (\d+)%,#000\)", CSS)
    d = re.search(r"\.mode-badge\{ color:color-mix\(in srgb,var\(--c\) (\d+)%,#fff\)", CSS)
    assert m and d
    page = THEMES[theme]["page"]
    for base in (page, over(GREY, page, 0.07)):
        for st in MODE_STYLE.values():
            c = hexrgb(st["color"])
            fg = (
                over(c, (0, 0, 0), int(m.group(1)) / 100)
                if theme == "light"
                else over(c, (255, 255, 255), int(d.group(1)) / 100)
            )
            bg = over(c, base, 0.12)
            assert contrast_ratio(fg, bg) >= AA, (theme, st["name"])


def test_white_on_accent_and_status_fills():
    """Solid chips with white text: hero chip (accent / ok / bad)."""
    white = (255, 255, 255)
    fills = [hexrgb(css_var(t)) for t in ("--accent", "--accent-2", "--bad")]
    fills.append(hexrgb(re.search(r"\.hero-chip\.ok\{ background:(#[0-9A-Fa-f]{6})", CSS).group(1)))
    for fill in fills:
        assert contrast_ratio(white, fill) >= AA, fill


def test_every_coloured_line_has_a_name_and_a_matching_code_prefix():
    from sgtransit.stations import LINE_NAMES, line_code

    assert set(MRT_LINE_COLORS) == set(LINE_NAMES)
    for route, code in {
        "NSL": "NS",
        "ewl": "EW",
        "CG1": "CG",
        "TEL": "TE",
        "DTL": "DT",
        "BPL": "BP",
        "JRL": "JR",
    }.items():
        assert line_code(route) == code and code in MRT_LINE_COLORS

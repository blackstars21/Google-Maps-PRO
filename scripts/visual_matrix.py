"""Repeatable screenshot matrix: widths x light/dark x (home, results), plus overflow checks.

    DEMO_MODE=1 streamlit run app.py --server.port 8501 &
    python scripts/visual_matrix.py                      # -> ./visual-matrix/*.png
    python scripts/visual_matrix.py --url http://localhost:8501 --out /tmp/shots --widths 320 390

Exits non-zero if any page scrolls horizontally or has content outside the viewport.
Needs Playwright + Chromium (already used by scripts/keep_alive.py).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

TRIP = "?s=1.3544,103.9453&e=1.284,103.8515&fn=Tampines%20MRT&tn=Raffles%20Place%20MRT"
OVERFLOW_JS = """() => {
  const W = document.documentElement.clientWidth, bad = [];
  document.querySelectorAll('[data-testid=stMain] *').forEach(e => {
    const r = e.getBoundingClientRect();
    if (r.width && (r.right > W + 1 || r.left < -1)) bad.push((e.className || e.tagName).toString().slice(0, 40));
  });
  return [document.documentElement.scrollWidth - W, bad.slice(0, 5)];
}"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--out", default="visual-matrix")
    ap.add_argument("--widths", type=int, nargs="+", default=[320, 360, 390, 430, 768, 1280])
    ap.add_argument("--height", type=int, default=1900, help="tall enough to capture the whole results page")
    ap.add_argument("--chromium", default=None, help="path to a Chromium binary if Playwright cannot find its own")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failures = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chromium) if args.chromium else p.chromium.launch()
        for width in args.widths:
            for scheme in ("light", "dark"):
                ctx = browser.new_context(viewport={"width": width, "height": args.height}, color_scheme=scheme)
                page = ctx.new_page()
                for name, query, wait in (("home", "", ".brand-title"), ("results", TRIP, ".hero")):
                    page.goto(args.url.rstrip("/") + "/" + query)
                    page.wait_for_selector(wait, timeout=30_000)
                    page.wait_for_timeout(1200)
                    page.screenshot(path=str(out / f"{name}-{width}-{scheme}.png"))
                    scroll, bad = page.evaluate(OVERFLOW_JS)
                    status = "ok" if scroll <= 0 and not bad else "OVERFLOW"
                    failures += status != "ok"
                    print(f"{name:8} {width:5} {scheme:5} {status} {bad if bad else ''}")
                ctx.close()
        browser.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

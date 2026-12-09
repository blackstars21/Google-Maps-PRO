"""Wake / touch the Streamlit Community Cloud app so it doesn't hibernate.

Community Cloud sleeps an app after ~12 h without a *browser WebSocket* session
(plain HTTP pings don't count), so we open it in headless Chromium, click the
"get this app back up" button if needed, and hold the socket open briefly.
Retries a few times because a cold start can take over a minute.
"""

from __future__ import annotations

import os
import sys
import time

from playwright.sync_api import sync_playwright

URL = os.environ["APP_URL"]
ATTEMPTS = 3
DEADLINE_S = 120


def touch(page) -> bool:
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    deadline = time.time() + DEADLINE_S
    while time.time() < deadline:
        for frame in page.frames:  # top-level page + Community Cloud's inner iframe
            try:
                wake = frame.locator("button:has-text('get this app back up')")
                if wake.count() and wake.first.is_visible():
                    print("App was asleep — clicking the wake-up button")
                    wake.first.click()
                    time.sleep(3)
            except Exception:  # noqa: BLE001
                pass
            try:
                if frame.locator('[data-testid="stApp"], [data-testid="stAppViewContainer"]').count():
                    return True
            except Exception:  # noqa: BLE001
                pass
        time.sleep(2)
    return False


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for attempt in range(1, ATTEMPTS + 1):
                page = browser.new_page()
                print(f"[{attempt}/{ATTEMPTS}] {URL}")
                if touch(page):
                    page.wait_for_timeout(8_000)  # let the WebSocket register as real traffic
                    print("OK — app is awake and the WebSocket connected.")
                    return 0
                print(f"Not ready. Final URL: {page.url} | Title: {page.title()}")
                page.close()
                time.sleep(10)
        finally:
            browser.close()
    print("FAILED — app never mounted.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

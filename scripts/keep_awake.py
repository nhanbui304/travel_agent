"""Open each Streamlit Community Cloud app in a real browser and wake it if asleep.

Usage: APP_URLS="https://a.streamlit.app/ https://b.streamlit.app/" python scripts/keep_awake.py
Exits with code 1 if any app is still asleep, so the GitHub Actions run turns red.
"""

import os
import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

WAKE_BUTTON = "button:has-text('get this app back up')"
SLEEP_TEXT = "text=/gone to sleep/i"


def visit(page, url: str) -> bool:
    """Return True if the app ends up awake."""
    page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(5_000)

    if page.locator(WAKE_BUTTON).count() > 0:
        print(f"WAKE  {url}  (was sleeping, clicking wake-up button)")
        page.locator(WAKE_BUTTON).first.click()
        # The app container needs time to boot after a wake-up.
        try:
            page.wait_for_selector(SLEEP_TEXT, state="detached", timeout=180_000)
        except PlaywrightTimeout:
            print(f"FAIL  {url}  (still showing the sleep screen)")
            return False
        page.wait_for_timeout(20_000)
    else:
        print(f"OK    {url}  (already awake)")
        # Stay a little so the visit counts as real activity.
        page.wait_for_timeout(15_000)
    return True


def main() -> int:
    urls = os.environ.get("APP_URLS", "").split()
    if not urls:
        print("Set APP_URLS to one or more app URLs separated by spaces.")
        return 1

    all_awake = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for url in urls:
            try:
                all_awake = visit(page, url) and all_awake
            except PlaywrightTimeout:
                print(f"FAIL  {url}  (page did not load in time)")
                all_awake = False
        browser.close()
    return 0 if all_awake else 1


if __name__ == "__main__":
    sys.exit(main())

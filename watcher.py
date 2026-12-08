import json
import os
import requests
from playwright.sync_api import sync_playwright
import re

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
STATE_FILE = "seen_showtimes.json"

TARGETS = [
    {"name": "TriNoma", "url": "https://www.ayalaallaccess.com/sites/Trinoma/1006"},
    {"name": "Vertis North", "url": "https://www.ayalaallaccess.com/sites/Ayala-Malls-Vertis-North/1021"},
    {"name": "SM North EDSA", "url": "https://www.smcinema.com/sites/SM-City-North-Edsa/2002"},
]

TARGET_DATES = [r"18\s*Dec", r"19\s*Dec", r"21\s*Dec", r"22\s*Dec", r"23\s*Dec"]
MOVIE_KEYWORD = "DOOMSDAY"


def load_seen():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen_set):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen_set), f, indent=2)


def send_discord_alert(lines):
    msg = "@everyone **New Avengers: Doomsday Screening(s) Detected!**\n" + "\n".join(lines)
    requests.post(WEBHOOK_URL, json={"content": msg[:1950]}, timeout=15)


def scrape_schedules():
    found = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        for cinema in TARGETS:
            try:
                page.goto(cinema["url"], wait_until="networkidle", timeout=45000)
                page.wait_for_timeout(2000)

                accept_btn = page.locator("button:has-text('Accept')").first
                if accept_btn.count() > 0 and accept_btn.is_visible():
                    accept_btn.click()
                    page.wait_for_timeout(500)

                for date_str in TARGET_DATES:
                    date_tab = (
    page.locator("button, a, [role='tab'], div, span")
    .filter(has_text=re.compile(date_str, re.IGNORECASE))
    .first
)
                    if date_tab.count() > 0:
                        date_tab.click()
                        page.wait_for_timeout(1500)

                        body_text = page.inner_text("body")
                        if MOVIE_KEYWORD in body_text.upper():
                            lines = [l.strip() for l in body_text.splitlines() if l.strip()]
                            for i, line in enumerate(lines):
                                if MOVIE_KEYWORD in line.upper():
                                    snippet = " | ".join(lines[i : i + 12])
                                    found.add(f"[{cinema['name']} - {date_str}] {snippet}")
            except Exception as e:
                print(f"Error checking {cinema['name']}: {e}")

        browser.close()
    return found


if __name__ == "__main__":
    seen = load_seen()
    current = scrape_schedules()
    new_items = sorted(current - seen)
    if new_items:
        print("New slots found:", new_items)
        send_discord_alert(new_items)
        seen.update(new_items)
        save_seen(seen)
    else:
        print("No new changes.")

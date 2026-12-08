import json
import os
import re
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
STATE_FILE = "seen_showtimes.json"

TARGETS = [
    {"name": "TriNoma", "url": "https://www.ayalaallaccess.com/sites/Trinoma/1006"},
    # Replace 1021 with the actual Vertis North site ID from ayalaallaccess.com/cinemas
    {"name": "Vertis North", "url": "https://www.ayalaallaccess.com/sites/Ayala-Malls-Vertis-North/1021"},
    {"name": "SM North EDSA", "url": "https://www.smcinema.com/sites/SM-City-North-Edsa/2002"},
]

TARGET_DATES = [r"18\s*Dec", r"19\s*Dec", r"21\s*Dec", r"22\s*Dec", r"23\s*Dec"]
MOVIE_KEYWORD = "DOOMSDAY"
STOP_MARKERS = {"Coming soon", "Home"}


def load_seen():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen_set):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen_set), f, indent=2)


def extract_movie_snippet(lines, start_idx):
    collected = []
    for line in lines[start_idx : start_idx + 25]:
        if line in STOP_MARKERS:
            break
        collected.append(line)
    return " | ".join(collected)


def send_discord_alert(lines):
    header = "@everyone **New Avengers: Doomsday Screening(s) Detected!**\n"
    chunk = header
    for line in lines:
        if len(chunk) + len(line) + 1 > 1900:
            resp = requests.post(WEBHOOK_URL, json={"content": chunk}, timeout=15)
            resp.raise_for_status()
            chunk = line + "\n"
        else:
            chunk += line + "\n"
    if chunk.strip():
        resp = requests.post(WEBHOOK_URL, json={"content": chunk}, timeout=15)
        resp.raise_for_status()


def scrape_schedules():
    found = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        for cinema in TARGETS:
            page = browser.new_page(
                viewport={"width": 1920, "height": 1080},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                locale="en-PH",
                timezone_id="Asia/Manila",
            )
            page.set_default_timeout(30000)

            try:
                page.goto(cinema["url"], wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(3000)

                tile_count = page.locator(".v-date-picker-date").count()
                preview = " | ".join(
                    line.strip() for line in page.inner_text("body").splitlines() if line.strip()
                )[:220]
                print(f"[{cinema['name']}] title={page.title()!r} tiles={tile_count} preview={preview!r}")

                accept_btn = page.locator("button:has-text('Accept')").first
                if accept_btn.count() > 0 and accept_btn.is_visible():
                    accept_btn.click()
                    page.wait_for_timeout(500)

                for date_str in TARGET_DATES:
                    date_pattern = re.compile(date_str, re.IGNORECASE)
                    date_tab = page.locator(".v-date-picker-date").filter(has_text=date_pattern).first

                    # Fallback if SM Cinema uses a different tab element class
                    if date_tab.count() == 0:
                        date_tab = (
                            page.locator("button, a, [role='tab']")
                            .filter(has_text=date_pattern)
                            .first
                        )

                    if date_tab.count() > 0:
                        date_tab.dispatch_event("click")
                        page.wait_for_timeout(2000)

                        body_text = page.inner_text("body")
                        if MOVIE_KEYWORD in body_text.upper():
                            lines = [l.strip() for l in body_text.splitlines() if l.strip()]
                            clean_date = date_str.replace(r"\s*", " ")
                            for i, line in enumerate(lines):
                                if MOVIE_KEYWORD in line.upper():
                                    snippet = extract_movie_snippet(lines, i)
                                    found.add(f"[{cinema['name']} - {clean_date}] {snippet}")
            except Exception as e:
                print(f"Error checking {cinema['name']}: {e}")
            finally:
                page.close()

        browser.close()

    print(f"Total scraped items: {len(found)}")
    for item in sorted(found):
        print("SCRAPED:", item[:120])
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

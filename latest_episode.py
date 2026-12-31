#!/usr/bin/env python3
"""
Find the highest-numbered TWiV episode currently on microbe.tv.
Prints the episode number to stdout so it can be used in shell scripts.
"""

import re
import sys
import requests
from bs4 import BeautifulSoup

ARCHIVE_URL = "https://www.microbe.tv/twiv/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TWiVPickScraper/1.0)"}
EPISODE_RE = re.compile(r"/twiv/twiv-(\d+)(?:-|/)", re.IGNORECASE)


def find_latest_episode():
    try:
        resp = requests.get(ARCHIVE_URL, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"Error fetching archive: {e}", file=sys.stderr)
        sys.exit(1)

    soup = BeautifulSoup(resp.text, "html.parser")
    numbers = set()
    for a in soup.find_all("a", href=True):
        m = EPISODE_RE.search(a["href"])
        if m:
            numbers.add(int(m.group(1)))

    if not numbers:
        print("No episodes found on archive page", file=sys.stderr)
        sys.exit(1)

    return max(numbers)


if __name__ == "__main__":
    print(find_latest_episode())
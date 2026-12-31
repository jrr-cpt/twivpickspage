#!/usr/bin/env python3
"""
TWiV Picks Extractor
Fetches TWiV episode pages from microbe.tv and extracts picks from the
"Picks of the Week", "Weekly Science Picks", "Science Podcast Pick of the
Week", "Science Book of the Week", and "Listener Pick(s)" sections.

Outputs a CSV with one row per pick:
  person, description, url, episode, section
"""

import csv
import re
import time
import argparse
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, NavigableString, Tag


EPISODE_URL = "https://www.microbe.tv/twiv/twiv-{num}/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; TWiVPicksExtractor/1.0)"
}

# Any Unicode dash/hyphen variant used as a separator between name and description
DASH_CHARS = r"[-–—−‐‑]"

# A line starts with a capitalized first name then a dash
PERSON_DASH_RE = re.compile(
    rf"^\s*([A-Z][A-Za-z.'\-]+(?:\s+[A-Z][A-Za-z.'\-]+){{0,2}})\s*{DASH_CHARS}\s*(.+)$"
)

# Headings that start a picks section. Each entry: (search phrase, canonical label).
# Order matters — more specific phrases come before more general ones.
SECTION_HEADINGS = [
    ("science podcast pick of the week", "Science Podcast Pick"),
    ("science book of the week",         "Science Book Pick"),
    ("science blog of the week",         "Science Blog Pick"),
    ("science website of the week",      "Science Website Pick"),
    ("science picks of the week",        "Weekly Science Picks"),
    ("weekly science picks",             "Weekly Science Picks"),
    ("weekly science pick",              "Weekly Science Picks"),
    ("picks of the week",                "Picks of the Week"),
    ("weekly picks",                     "Picks of the Week"),   # <-- NEW (TWiV 1051+ format)
    ("listener picks of the week",       "Listener Picks"),
    ("listener picks",                   "Listener Picks"),
    ("listener pick of the week",        "Listener Picks"),
    ("listener pick",                    "Listener Picks"),
]

# Section headings that END a picks block (we stop collecting when we hit one).
STOP_HEADINGS = (
    "letters", "timestamps", "intro music", "music on twiv",
    "send your", "send your virology", "links for this episode",
    "contact numbers", "categories:", "tagged", "share this",
    "related posts", "leave a reply", "comments",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_descendant_of(elem, ancestor):
    """True if elem is contained within ancestor in the DOM."""
    cur = getattr(elem, "parent", None)
    while cur is not None:
        if cur is ancestor:
            return True
        cur = getattr(cur, "parent", None)
    return False


def find_picks_sections(content):
    """
    Scan the content area for picks-related section markers and return
    a list of (section_label, [block_elements]) pairs. Stops when it hits
    any stop-heading, another picks marker, or leaves the content container.
    """
    candidates = content.find_all(
        ["h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "p"]
    )

    markers = []
    for tag in candidates:
        text = tag.get_text(strip=True).lower()
        if not text:
            continue
        for pat, label in SECTION_HEADINGS:
            if pat in text:
                markers.append((tag, label))
                break

    if not markers:
        return []

    marker_ids = {id(m[0]) for m in markers}
    sections = []

    for marker, label in markers:
        blocks = []

        # Include the marker itself as a candidate block because legacy TWiV
        # often packs the heading and the pick list into the same <p>.
        if marker.name in ("p", "li", "div"):
            blocks.append(marker)

        for elem in marker.find_all_next():
            # Stop if we leave the main content container
            if content is not None and not _is_descendant_of(elem, content):
                break
            # Stop at another picks marker
            if id(elem) in marker_ids:
                break
            # Stop at any stop-term in headings, strong, b, p, or div tags
            if elem.name in ("h1", "h2", "h3", "h4", "h5", "h6",
                             "strong", "b", "p", "div"):
                t = elem.get_text(" ", strip=True).lower()
                if t and any(sh in t for sh in STOP_HEADINGS):
                    break
                # A new non-picks heading also ends the section
                if elem.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    if t and not any(pat in t for pat, _ in SECTION_HEADINGS):
                        break
            if elem.name in ("p", "li", "div"):
                # Skip if this element contains any already-collected block
                # (common with <div> wrappers that contain <p> we already grabbed).
                if any(b in elem.descendants for b in blocks):
                    continue
                blocks.append(elem)

        sections.append((label, blocks))

    return sections


def parse_pick_block(block, page_url):
    """
    Parse a block of HTML as one or more picks.
    Returns list of (person, description, url) tuples.

    Handles two formats:
      1. Modern:  "FirstName – description with <a>link</a>"
      2. Legacy:  "<strong>Name</strong> <a>link</a>" (no dash)
    """
    results = []

    # Split block children by <br> tags into "lines"
    lines = []
    current = []

    def flush():
        if current:
            lines.append(current[:])
            current.clear()

    for child in block.children:
        if isinstance(child, Tag) and child.name == "br":
            flush()
        else:
            current.append(child)
    flush()

    for line_nodes in lines:
        text_parts = []
        anchors = []
        bold_name = None

        for node in line_nodes:
            if isinstance(node, NavigableString):
                text_parts.append(str(node))
            elif isinstance(node, Tag):
                text_parts.append(node.get_text())
                # Record first leading bold text as the person's name
                if (bold_name is None
                        and node.name in ("strong", "b")
                        and not "".join(text_parts[:-1]).strip()):
                    bold_name = node.get_text(strip=True)
                anchors.extend(node.find_all("a", href=True))
                if node.name == "a" and node.get("href"):
                    anchors.append(node)

        full_text = re.sub(r"\s+", " ", "".join(text_parts)).strip()
        if not full_text:
            continue

        # Skip lines that are just section headings (shouldn't happen often)
        low = full_text.lower()
        if any(pat in low for pat, _ in SECTION_HEADINGS) and len(full_text) < 50:
            continue

        # Deduplicate anchors and pick the first href
        url = ""
        seen_hrefs = set()
        for a in anchors:
            href = a.get("href", "").strip()
            if href and href not in seen_hrefs:
                seen_hrefs.add(href)
                url = urljoin(page_url, href)
                break

        # ---- Format 1: dashed line ----
        m = PERSON_DASH_RE.match(full_text)
        if m:
            results.append((m.group(1).strip(), m.group(2).strip(), url))
            continue

        # ---- Format 2: bold name + link ----
        if bold_name and url:
            description = full_text
            if description.lower().startswith(bold_name.lower()):
                description = description[len(bold_name):].strip()
            description = re.sub(rf"^\s*{DASH_CHARS}\s*", "", description)
            if not description:
                for a in anchors:
                    description = a.get_text(strip=True)
                    if description:
                        break
            results.append((bold_name, description, url))
            continue

        # Otherwise skip the line

    return results


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def fetch_episode_picks(episode_num, session):
    """Fetch a TWiV page and return (title, list of pick dicts)."""
    url = EPISODE_URL.format(num=episode_num)
    try:
        resp = session.get(url, headers=HEADERS, timeout=20)
    except requests.RequestException as e:
        print(f"  Error fetching TWiV {episode_num}: {e}")
        return None, []

    if resp.status_code == 404:
        print(f"  TWiV {episode_num}: not found (404)")
        return None, []
    if resp.status_code != 200:
        print(f"  TWiV {episode_num}: HTTP {resp.status_code}")
        return None, []

    soup = BeautifulSoup(resp.text, "html.parser")
    title_tag = soup.find("h1", class_="entry-title") or soup.find("h1")
    title = title_tag.get_text(strip=True) if title_tag else f"TWiV {episode_num}"

    content = soup.find("div", class_="entry-content") or soup
    sections = find_picks_sections(content)

    all_picks = []
    seen_rows = set()  # dedupe (person, url) in case overlapping blocks

    for section_label, blocks in sections:
        section_had_structured = False

        for block in blocks:
            structured = parse_pick_block(block, url)
            if structured:
                section_had_structured = True
                for person, description, pick_url in structured:
                    key = (person.lower(), pick_url)
                    if key in seen_rows:
                        continue
                    seen_rows.add(key)
                    all_picks.append({
                        "person": person,
                        "description": description,
                        "url": pick_url,
                        "section": section_label,
                    })

        # Fallback for legacy sections with no parsable Name/link lines.
        if not section_had_structured:
            for block in blocks:
                text = re.sub(r"\s+", " ", block.get_text(" ", strip=True))
                if not text:
                    continue
                first_a = block.find("a", href=True)
                if not first_a:
                    continue
                pick_url = urljoin(url, first_a["href"])
                low_url = pick_url.lower()
                if ("cdn-cgi/l/email-protection" in low_url
                        or "/category/" in low_url
                        or "/tag/" in low_url
                        or low_url.startswith("mailto:")):
                    continue
                key = (section_label.lower(), pick_url)
                if key in seen_rows:
                    continue
                seen_rows.add(key)
                all_picks.append({
                    "person": section_label,
                    "description": text,
                    "url": pick_url,
                    "section": section_label,
                })

    return title, all_picks


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Extract picks (hosts + listeners + legacy formats) from TWiV episode pages."
    )
    parser.add_argument("--start", type=int, required=True, help="Starting episode number")
    parser.add_argument("--end", type=int, required=True, help="Ending episode number (inclusive)")
    parser.add_argument("--output", type=str, default="twiv_picks.csv", help="Output CSV filename")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay between requests (seconds)")
    parser.add_argument(
        "--parity", choices=["all", "odd", "even"], default="all",
        help="Which episode numbers to scrape (default: all)"
    )
    args = parser.parse_args()

    session = requests.Session()
    out_path = Path(args.output)

    if args.parity == "odd":
        episodes = [n for n in range(args.start, args.end + 1) if n % 2 == 1]
    elif args.parity == "even":
        episodes = [n for n in range(args.start, args.end + 1) if n % 2 == 0]
    else:
        episodes = list(range(args.start, args.end + 1))

    total_picks = 0
    episodes_done = 0

    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["person", "description", "url", "episode", "section"]
        )
        writer.writeheader()

        for num in episodes:
            print(f"Fetching TWiV {num}...")
            title, picks = fetch_episode_picks(num, session)

            if not picks:
                writer.writerow({
                    "person": "",
                    "description": "no picks",
                    "url": "",
                    "episode": num,
                    "section": "",
                })
                print(f"  – TWiV {num}: no picks found")
            else:
                section_counts = {}
                for p in picks:
                    section_counts[p["section"]] = section_counts.get(p["section"], 0) + 1
                for p in picks:
                    writer.writerow({
                        "person": p["person"],
                        "description": p["description"],
                        "url": p["url"],
                        "episode": num,
                        "section": p["section"],
                    })
                total_picks += len(picks)
                episodes_done += 1
                summary = ", ".join(f"{v} {k}" for k, v in section_counts.items())
                print(f"  ✓ {title}  ({summary})")

            time.sleep(args.delay)

    print(f"\nDone! Wrote {total_picks} picks from {episodes_done} episodes to {out_path.resolve()}")


if __name__ == "__main__":
    main()
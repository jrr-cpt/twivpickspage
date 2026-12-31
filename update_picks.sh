#!/usr/bin/env bash
# Auto-detect new TWiV episodes, scrape them, merge, rebuild HTML.
# Usage: ./update_picks.sh

set -e
cd "$(dirname "$0")"

MASTER="twiv_picks_master.csv"
NEW="twiv_picks_new.csv"
HTML="twiv_picks.html"
STATE_FILE=".last_scraped_episode"

# 1. What's the latest episode?
LATEST=$(python latest_episode.py)
echo "→ Latest TWiV episode: $LATEST"

# 2. Where did we leave off?
if [ -f "$STATE_FILE" ]; then
    LAST=$(cat "$STATE_FILE")
else
    LAST=0
fi
START=$((LAST + 1))

if [ "$START" -gt "$LATEST" ]; then
    echo "✓ Already up to date (last scraped: $LAST)"
    exit 0
fi

echo "→ Scraping TWiV $START–$LATEST…"
python twiv_picks.py --start "$START" --end "$LATEST" --output "$NEW" --delay 1.5

# 3. Merge into master
echo "→ Merging into $MASTER…"
python - <<EOF
import csv
from pathlib import Path

master = Path("$MASTER")
new    = Path("$NEW")

rows = []
seen = set()

def key(r):
    return (r.get("episode",""), r.get("person",""), r.get("url",""), r.get("description","")[:80])

if master.exists():
    with master.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            k = key(r)
            if k not in seen:
                seen.add(k)
                rows.append(r)

added = 0
with new.open(encoding="utf-8", newline="") as f:
    for r in csv.DictReader(f):
        k = key(r)
        if k not in seen:
            seen.add(k)
            rows.append(r)
            added += 1

fields = ["person", "description", "url", "episode", "section"]
with master.open("w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)

print(f"  Added {added} new picks (total rows: {len(rows)})")
EOF

# 4. Rebuild HTML
echo "→ Rebuilding $HTML…"
python make_picks_html.py "$MASTER" --output "$HTML"

# 5. Save state
echo "$LATEST" > "$STATE_FILE"
rm -f "$NEW"

echo "✓ Done — updated through TWiV $LATEST"
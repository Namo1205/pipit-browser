#!/usr/bin/env python3
"""Add the numbers of the day to a file. Run daily by .github/workflows/count.yml.

GitHub counts how often each file of a release is downloaded, and only ever
shows the totals so far. This keeps one line per day, so that docs/numbers.html
can show the difference between days. See pipit/updates.py for the files.
"""

import json
import os
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

RELEASES = "https://api.github.com/repos/Namo1205/pipit-browser/releases?per_page=100"
FILES = {"pipit-browser.deb": "installer", "check-new.json": "new",
         "check-month.json": "month", "check-day.json": "day"}
LATE = 12 * 3600


def totals(releases):
    found = dict.fromkeys(FILES.values(), 0)
    for release in releases:
        for asset in release["assets"]:
            if asset["name"] in FILES:
                found[FILES[asset["name"]]] += asset["download_count"]
    return found


def add(rows, date, counts):
    """One row per day, in order. A second run on a day replaces the first."""
    return [row for row in rows if row["date"] != date] + [{"date": date, **counts}]


def fetch(url):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "pipit-count"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urlopen(Request(url, headers=headers), timeout=30) as reply:
        return json.load(reply)


def day_of(now):
    """The day a count belongs to. GitHub often starts the nightly run late."""
    return time.strftime("%Y-%m-%d", time.gmtime(now - LATE))


def main(path):
    file = Path(path)
    rows = json.loads(file.read_text(encoding="utf-8")) if file.exists() else []
    rows = add(rows, day_of(time.time()), totals(fetch(RELEASES)))
    file.write_text(json.dumps(rows, indent=0) + "\n", encoding="utf-8")
    print(rows[-1])


if __name__ == "__main__":
    main(sys.argv[1])

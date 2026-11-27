#!/usr/bin/env python3
"""List every video posted in the last N months by the YouTube channels the
calendar has used, grouped by channel, in the same "Title - URL" style as
christmas-bar-calendar.txt.

Usage: scripts/channel-videos.py [output-file] [months]
  defaults: channel-videos.txt, 24

No dependencies: it calls the same internal API (innertube) that youtube.com's
own Videos tab uses, so it may break if YouTube changes that response format.
Covers each channel's Videos tab only (no Shorts or live streams). Dates are
approximate, worked out from YouTube's "3 months ago" style labels; anything
older than a year is only labelled "1 year ago", so it shows as "1+ year ago".
"""
import datetime
import json
import re
import sys
import urllib.request

CHANNELS = [
    ("Make and Drink", "@makeanddrink"),
    ("Anders Erickson", "@AndersErickson"),
    ("Steve the Bartender", "@StevetheBartender_"),
    ("The Educated Barfly", "@TheEducatedBarfly"),
    ("Truffles On The Rocks", "@TrufflesOnTheRocks"),
    ("Cocktail Time with Kevin Kos", "@KevinKos"),
    ("How To Drink", "@howtodrink"),
    ("Spike's Breezeway Cocktail Hour", "@BreezewayCocktailHour"),
    ("Vlad SlickBartender", "@VladSlickBartender"),
]

VIDEOS_TAB = "EgZ2aWRlb3PyBgQKAjoA"
CONTEXT = {"client": {"clientName": "WEB", "clientVersion": "2.20251120.01.00", "hl": "en"}}
UNIT_DAYS = {"second": 0, "minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30.44, "year": 365.25}
AGO = re.compile(r"(\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago")


def post(endpoint, body):
    req = urllib.request.Request(
        f"https://www.youtube.com/youtubei/v1/{endpoint}?prettyPrint=false",
        data=json.dumps({"context": CONTEXT, **body}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def find_all(obj, key):
    """Yield every value stored under `key` anywhere in a nested JSON object, in document order."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from find_all(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from find_all(v, key)


def parse_lockup(lockup):
    """Return (video_id, title, age_in_months) for one video tile, or None."""
    if lockup.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO":
        return None
    meta = lockup["metadata"]["lockupMetadataViewModel"]
    title = meta["title"]["content"]
    texts = [p["text"]["content"] for p in find_all(meta.get("metadata", {}), "metadataParts") for p in p]
    for t in texts:
        m = AGO.search(t)
        if m:
            n, unit = int(m.group(1)), m.group(2)
            months = n * 12 if unit == "year" else n if unit == "month" else n * UNIT_DAYS[unit] / 30.44
            return lockup["contentId"], title, months
    return lockup["contentId"], title, None  # premieres/scheduled: no age label


def channel_videos(handle, max_months):
    resolved = post("navigation/resolve_url", {"url": f"https://www.youtube.com/{handle}"})
    browse_id = resolved["endpoint"]["browseEndpoint"]["browseId"]
    page = post("browse", {"browseId": browse_id, "params": VIDEOS_TAB})
    today = datetime.date.today()
    while True:
        for lockup in find_all(page, "lockupViewModel"):
            v = parse_lockup(lockup)
            if not v:
                continue
            vid, title, months = v
            # "1 year ago" covers 12-23 months, so a whole-year label only counts if all of it is in range.
            if months is not None and months >= max_months:
                return  # the tab is newest first, so everything after this is older
            if months is None:
                when = ""
            elif months >= 12:
                when = " (1+ year ago)"  # YouTube gives no finer detail than whole years here
            else:
                when = f" (~{today - datetime.timedelta(days=months * 30.44):%Y-%m})"
            yield vid, title, when
        # The video grid's "load more" item comes first; later ones belong to other page sections.
        more = next(find_all(page, "continuationItemRenderer"), None)
        token = next(find_all(more, "token"), None) if more else None
        if not token:
            return
        page = post("browse", {"continuation": token})


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "channel-videos.txt"
    max_months = int(sys.argv[2]) if len(sys.argv) > 2 else 24
    lines = [f"Videos from the last {max_months} months (generated {datetime.date.today()}, dates approximate)"]
    total = 0
    for name, handle in CHANNELS:
        print(f"Fetching {name}...", file=sys.stderr)
        lines += ["", name]
        try:
            for vid, title, when in channel_videos(handle, max_months):
                lines.append(f"{title} - https://www.youtube.com/watch?v={vid}{when}")
                total += 1
        except Exception as e:  # keep going so one broken channel doesn't lose the rest
            print(f"  failed: {e}", file=sys.stderr)
            lines.append(f"(failed to fetch: {e})")
    with open(out_path, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote {total} videos to {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()

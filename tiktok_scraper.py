"""
TikTok Scraper — uses TikTokApi (davidteather/TikTok-Api on GitHub)
Modes: hashtag | user | trending | search

Setup (one-time):
  pip install TikTokApi
  playwright install chromium

Run:
  python tiktok_scraper.py --mode hashtag --query cooking --count 50
  python tiktok_scraper.py --mode user    --query charlidamelio --count 30
  python tiktok_scraper.py --mode trending                      --count 20
  python tiktok_scraper.py --mode search  --query "pasta recipe" --count 40

How to get ms_token (needed to avoid blocks):
  1. Open TikTok in your browser and log in (or just browse a bit).
  2. Open DevTools → Application → Cookies → www.tiktok.com
  3. Copy the value of the cookie named "msToken"
  4. Paste it below or pass via --ms-token flag.
"""

import asyncio
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

def _load_tiktok_api():
    """Import TikTokApi lazily so --help and extract_video work without it."""
    try:
        from TikTokApi import TikTokApi
    except ImportError:
        print("TikTokApi not installed. Run:  pip install TikTokApi")
        sys.exit(1)
    return TikTokApi


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _created_at(value):
    """ISO-8601 UTC for a createTime epoch, or None when missing/invalid.

    Previously a missing createTime silently became 1970-01-01, and
    datetime.utcfromtimestamp() is deprecated since Python 3.12.
    """
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def extract_video(video) -> dict:
    """Pull all fields we care about from a TikTokApi video object."""
    v = _as_dict(getattr(video, "as_dict", None))

    author = _as_dict(v.get("author"))
    stats = _as_dict(v.get("stats"))
    author_stats = _as_dict(v.get("authorStats"))
    video_info = _as_dict(v.get("video"))
    music = _as_dict(v.get("music"))
    challenges = v.get("challenges") if isinstance(v.get("challenges"), list) else []

    return {
        "id": v.get("id"),
        "created_at": _created_at(v.get("createTime")),
        # caption
        "description": v.get("desc", ""),
        "hashtags": [
            tag["hashtagName"]
            for tag in challenges
            if isinstance(tag, dict) and tag.get("hashtagName")
        ],
        # engagement
        "views": stats.get("playCount", 0),
        "likes": stats.get("diggCount", 0),
        "comments": stats.get("commentCount", 0),
        "shares": stats.get("shareCount", 0),
        # author
        "author_username": author.get("uniqueId", ""),
        "author_nickname": author.get("nickname", ""),
        "author_followers": author_stats.get("followerCount", 0),
        "author_following": author_stats.get("followingCount", 0),
        "author_verified": author.get("verified", False),
        # video link  (direct download URL, expires after a few hours)
        "video_url": video_info.get("downloadAddr", ""),
        "cover_url": video_info.get("cover", ""),
        "duration_sec": video_info.get("duration", 0),
        "music_title": music.get("title", ""),
    }


class EmptyResultError(RuntimeError):
    """Scrape finished with zero videos — almost always a block, not
    a genuinely empty feed. Raised instead of writing [] and exiting 0."""


def dedupe_videos(videos):
    """Drop later repeats of the same video id, keeping first-seen order.
    Videos without an id cannot be deduped and are always kept."""
    seen = set()
    out = []
    for video in videos:
        vid = video.get("id") if isinstance(video, dict) else None
        if vid:
            if vid in seen:
                continue
            seen.add(vid)
        out.append(video)
    return out


def write_output(videos, out_path: Path):
    """Write videos as JSON atomically: dump to a temp file in the same
    directory, then os.replace() it over the target, so a crash mid-dump
    can never leave a truncated JSON file behind."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(videos, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, out_path)


async def _collect(api, mode: str, query: str, count: int, videos_data: list):
    """Append extracted videos for one mode into videos_data (in place,
    so a caller can partial-save whatever was collected before an error)."""
    if mode == "hashtag":
        print(f"Scraping hashtag: #{query}")
        source = api.hashtag(name=query).videos(count=count)
    elif mode == "user":
        print(f"Scraping user: @{query}")
        source = api.user(username=query).videos(count=count)
    elif mode == "trending":
        print("Scraping trending / For You feed")
        source = api.trending.videos(count=count)
    elif mode == "search":
        print(f"Scraping search: '{query}'")
        source = api.search.videos(query, count=count)
    else:  # argparse restricts mode; defensive only
        raise ValueError(f"unknown mode: {mode}")
    async for video in source:
        videos_data.append(extract_video(video))
        print(f"  [{len(videos_data)}/{count}] {getattr(video, 'id', '?')}")


async def scrape(mode: str, query: str, count: int, ms_token, out_path: Path,
                 headless: bool = False):
    videos_data = []

    TikTokApi = _load_tiktok_api()
    try:
        async with TikTokApi() as api:
            # ms_token helps bypass TikTok's bot detection — highly recommended
            await api.create_sessions(
                ms_tokens=[ms_token] if ms_token else [],
                num_sessions=1,
                sleep_after=5,
                headless=headless,
                browser="chromium",
            )
            await _collect(api, mode, query, count, videos_data)
    except Exception:
        # Partial save: a mid-scrape failure (block, timeout, one malformed
        # video) must not discard everything collected so far. Write what
        # we have, then re-raise so the exit code still signals failure.
        partial = dedupe_videos(videos_data)
        if partial:
            write_output(partial, out_path)
            print(f"\nScrape failed part-way — saved {len(partial)} videos "
                  f"collected so far → {out_path}", file=sys.stderr)
        raise

    videos_data = dedupe_videos(videos_data)
    if not videos_data:
        raise EmptyResultError(
            f"No videos returned for mode '{mode}'"
            + (f" query '{query}'" if query else "")
            + " — TikTok likely blocked the scrape (try a fresh msToken) "
              "or the query genuinely has no videos. Nothing was written."
        )

    write_output(videos_data, out_path)
    print(f"\nSaved {len(videos_data)} videos → {out_path}")


def normalize_query(mode: str, query: str) -> str:
    """Accept '#cooking' / '@user' as typed; the API wants the bare name."""
    query = (query or "").strip()
    if mode == "hashtag":
        query = query.lstrip("#").strip()
    elif mode == "user":
        query = query.lstrip("@").strip()
    return query


def build_output_path(mode: str, query: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    # Query text is user input: keep the slug inside output/. The old
    # space/#-only replace let '../../etc/passwd' escape the directory.
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", query or "").strip("._-")[:60].strip("._-")
    filename = f"tiktok_{mode}_{slug or 'feed'}_{ts}.json"
    return Path(__file__).parent / "output" / filename


def positive_int(value: str) -> int:
    count = int(value)
    if count <= 0:
        raise argparse.ArgumentTypeError("--count must be a positive integer")
    return count


def main():
    parser = argparse.ArgumentParser(description="TikTok scraper")
    parser.add_argument("--mode", choices=["hashtag", "user", "trending", "search"],
                        required=True)
    parser.add_argument("--query", default="",
                        help="Hashtag name, username, or search term (not needed for trending)")
    parser.add_argument("--count", type=positive_int, default=30,
                        help="Number of videos to fetch (default: 30)")
    parser.add_argument("--ms-token", default=os.environ.get("TIKTOK_MS_TOKEN"),
                        help="TikTok msToken cookie value (or set TIKTOK_MS_TOKEN env var)")
    parser.add_argument("--headless", action="store_true",
                        help="Run Chromium headless (servers/CI with no display; "
                             "headed is the default, less bot detection)")
    parser.add_argument("--out", default=None,
                        help="Output JSON file path (default: auto-named in ./output/)")
    args = parser.parse_args()

    args.query = normalize_query(args.mode, args.query)
    if args.mode in ("hashtag", "user", "search") and not args.query:
        parser.error(f"--query is required for mode '{args.mode}'")

    out_path = Path(args.out) if args.out else build_output_path(args.mode, args.query)

    if not args.ms_token:
        print("Warning: no msToken provided. TikTok may block requests.")
        print("See the top of this file for how to get one.\n")

    try:
        asyncio.run(scrape(args.mode, args.query, args.count, args.ms_token, out_path,
                           headless=args.headless))
    except EmptyResultError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

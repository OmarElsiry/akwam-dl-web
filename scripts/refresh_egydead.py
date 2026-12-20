"""Prepare an offline index of publicly listed titles for a release.

Run from the repository root with python -m scripts.refresh_egydead.
Only names, posters, permanent page links and public embed identifiers are
retained. Never store a user's session or a short-lived media playlist.
"""
import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from api import egydead_ca as source

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "api" / "egydead_titles.json"
FEATURES = ("Batman", "Dune", "The Boys", "Breaking Bad", "Paper Tiger", "Onslaught",
            "Sunshine Girls", "John Wick", "Harry Potter", "Avengers", "Spider Man",
            "The Lord of the Rings", "The Dark Knight", "Avatar", "Joker", "Matrix")


def selection():
    # Use the same featured titles as the app, then the provider's current picks.
    text = (ROOT / "catalog.js").read_text(encoding="utf-8")
    featured = re.findall(r'"name":\s*"([^"]+)"', text)
    seen = set()
    for query in dict.fromkeys([*FEATURES, *featured]):
        for card in source.search(re.sub(r"[^\w\s]", "", query)):
            if title_id(card) not in seen:
                seen.add(title_id(card))
                yield card
    home = source._loader(source.BASE + "/", "channel")
    for category in home["channel"]["content"]["data"]:
        if category.get("slug") not in {"Movies", "trending", "Action", "anime-movies-series",
                                         "Netflix", "Family-movies", "Drama-Movies", "horror_movies"}:
            continue
        for card in source.cards(category["content"]["data"]):
            if card["type"] == "movie" and title_id(card) not in seen:
                seen.add(title_id(card))
                yield card


def title_id(card):
    return source.TITLE_PATH.fullmatch(urlsplit(card["url"]).path)["title"]


def embed_id(page):
    for server in page["servers"]:
        match = re.fullmatch(r"https://egybestvid\.com/embed-([A-Za-z0-9_-]+)\.html", server["url"])
        if match:
            return match[1]
    return None


def collect(card):
    url = card["url"]
    data = source._title_page(url, "title")
    if card["type"] == "movie":
        video = embed_id(source.playback(url, data, "title"))
        return {**card, "video": video} if video else None
    seasons = {}
    for season in source.season_links(url, data):
        number = season["season_number"]
        episodes = source.episode_links(season["url"], data, number)
        if not episodes:
            episodes = source.episodes(season["url"])
        available = {}
        for episode in episodes:
            video = embed_id(source.watch(episode["url"]))
            if video:
                available[str(episode["episode"])] = video
        if available:
            seasons[str(number)] = available
    return {**card, "seasons": seasons} if seasons else None


def publish(items, output=OUTPUT):
    if not items:
        raise RuntimeError("No titles returned. Keeping the previous catalogue.")
    # Search and homepage versions of the same title can carry different slugs.
    distinct = {}
    for card in items.values():
        distinct.setdefault(title_id(card), card)
    today = datetime.now(timezone.utc).date().isoformat()
    records = sorted(distinct.values(), key=lambda item: int(title_id(item)))
    lines = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in records]
    content = '{"date":"' + today + '","titles":[\n' + ",\n".join(lines) + "\n]}\n"
    temporary = output.with_suffix(".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(output)
    print("Indexed", len(records), "titles")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=OUTPUT.with_suffix(".partial"))
    args = parser.parse_args()
    # Space out ordinary, anonymous public page requests, one at a time.
    fetch = source.page
    last_request = 0.0

    def spaced(*args, **kwargs):
        nonlocal last_request
        delay = 1.0 - (time.monotonic() - last_request)
        if delay > 0:
            time.sleep(delay)
        last_request = time.monotonic()
        return fetch(*args, **kwargs)

    source.page = spaced
    items = json.loads(args.work.read_text(encoding="utf-8")) if args.work.exists() else {}
    picks = list(selection())
    print("Titles selected", len(picks), "Series", sum(i["type"] == "series" for i in picks))
    for card in sorted(picks, key=lambda c: c["type"]):
        if card["url"] in items:
            continue
        print("Checking", card["name"], flush=True)
        record = collect(card)
        if record:
            items[card["url"]] = record
            args.work.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    publish(items)
    args.work.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

"""Serve public metadata from the release index when a live catalogue is unavailable."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from . import egydead_ca
from .public_catalogue import CatalogueNotFound, CatalogueUnavailable, VerificationRequired

INDEX_PATH = Path(__file__).with_name("egydead_titles.json")


@lru_cache(maxsize=1)
def read():
    try:
        data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        return data["date"], {urlsplit(t["url"]).path: t for t in data["titles"]}
    except (OSError, KeyError, ValueError, TypeError):
        return None, {}


def _words(text):
    folded = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(c for c in folded if not unicodedata.combining(c))
    return re.findall(r"\w+", normalized)


_retry_after = 0.0


def _with_fallback(live, saved, value):
    """Pause live reads after a verification prompt. Never reuse a browser session."""
    global _retry_after
    if monotonic() >= _retry_after:
        try:
            return live(value)
        except CatalogueNotFound:
            # A removed listing is authoritative. Do not restore its old player.
            raise
        except VerificationRequired:
            _retry_after = monotonic() + 300
        except CatalogueUnavailable:
            pass
    return saved(value)


def search(query):
    return _with_fallback(egydead_ca.search, _saved_search, query)


def _saved_search(query):
    date, titles = read()
    words = _words(query)
    if not words:
        return []
    phrase = " ".join(words)
    matches = []
    for title in titles.values():
        name = " ".join(_words(title["name"]))
        dated = (name + " " + title["year"]).strip()
        if all(word in dated for word in words):
            item = {field: title[field] for field in ("name", "year", "type", "url", "poster", "source")}
            item["catalogue_date"] = date
            relevance = (phrase in (name, dated), dated.startswith(phrase), phrase in dated, title["year"])
            matches.append((relevance, item))
    if not matches:
        raise CatalogueUnavailable("No indexed matches")
    matches.sort(key=lambda result: result[0], reverse=True)
    return [item for _, item in matches[:60]]


def _item(url):
    parts = urlsplit(url)
    if not egydead_ca.owns(url) or parts.query or parts.fragment:
        raise CatalogueUnavailable("Invalid EgyDead title")
    path = parts.path.rstrip("/")
    title_path = path.split("/season/")[0]
    item = read()[1].get(title_path)
    if not item:
        raise CatalogueUnavailable("EgyDead title unavailable")
    return item, path[len(title_path):]


def seasons(url):
    return listing(url, "seasons")["seasons"]


def _saved_seasons(url):
    item, suffix = _item(url)
    if suffix or not item.get("seasons"):
        raise CatalogueUnavailable("EgyDead seasons unavailable")
    return [{"name": f"Season {n}", "season_number": int(n), "url": f"{url.rstrip('/')}/season/{n}"}
            for n in sorted(item["seasons"], key=int)]


def episodes(url):
    return listing(url, "episodes")["episodes"]


def listing(url, collection, offset=0):
    if offset:
        return egydead_ca.listing(url, collection, offset)
    saved = _saved_seasons if collection == "seasons" else _saved_episodes
    return _with_fallback(lambda u: egydead_ca.listing(u, collection),
                          lambda u: {collection: saved(u)}, url)


def _saved_episodes(url):
    item, suffix = _item(url)
    path = re.fullmatch(r"/season/(\d+)", suffix)
    episodes = item.get("seasons", {}).get(path[1]) if path else None
    if not episodes:
        raise CatalogueUnavailable("EgyDead episodes unavailable")
    return [{"name": f"Episode {n}", "episode": int(n), "url": f"{url.rstrip('/')}/episode/{n}",
             "type": "episode"} for n in sorted(episodes, key=int)]


def watch(url):
    return _with_fallback(egydead_ca.watch, _saved_watch, url)


def exact_player(name, year, season=None, episode=None):
    """Return a single confirmed release, keeping the actual source on the result."""
    kind = 'series' if episode is not None else 'movie'
    words = _words(name)
    if not words or not year or (season is None) != (episode is None):
        return None
    matches = [r for r in search(name) if r.get('type') == kind and str(r.get('year')) == year
               and _words(r.get('name', '')) == words]
    if len(matches) != 1:
        return None
    url = matches[0]['url'].rstrip('/')
    parts = urlsplit(url)
    path = egydead_ca.TITLE_PATH.fullmatch(parts.path)
    if not egydead_ca.owns(url) or parts.query or parts.fragment or not path or path['season']:
        return None
    if episode is not None:
        url += f'/season/{season}/episode/{episode}'
        name += f' · S{season} E{episode}'
    # watch() checks the title, season and episode IDs against the URL.
    detail = watch(url)
    if _words(detail.get('title', '')) != _words(name):
        return None
    servers = [s for s in detail.get('servers', []) if egydead_ca.EMBED_URL.fullmatch(s.get('url', ''))]
    if servers:
        return {'url': url, 'title': detail['title'], 'source': 'egydead', 'servers': servers}


def _saved_watch(url):
    item, suffix = _item(url)
    name = item["name"]
    video = item.get("video")
    if suffix:
        path = re.fullmatch(r"/season/(\d+)/episode/(\d+)", suffix)
        if not path:
            raise CatalogueUnavailable("Invalid episode")
        video = item.get("seasons", {}).get(path[1], {}).get(path[2])
        name += f" · S{path[1]} E{path[2]}"
    if not video or not re.fullmatch(r"[A-Za-z0-9_-]+", video):
        raise CatalogueUnavailable("No indexed player for this title")
    return {"title": name, "catalogue_date": read()[0], "downloads": [],
            "servers": [{"name": "egybestvid.com", "url": f"https://egybestvid.com/embed-{video}.html"}]}

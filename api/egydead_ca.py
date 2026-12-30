"""EgyDead.ca publishes search, title and episode data in its HTML page loaders."""
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from itertools import islice, zip_longest
from urllib.parse import quote, unquote, urlsplit

import httpx

from .provider_links import EPISODE_SUFFIX, SEASON_NAMES, SEASON_SUFFIX, TITLE_PREFIX
from .public_catalogue import CatalogueNotFound, CatalogueUnavailable, on_site, page, player_url
from .release_quality import camera_release

BASE = "https://egydead.ca"
ORIGINS = {BASE, "https://www.egydead.ca"}
EMBED_URL = re.compile(r"https://egybestvid\.com/embed-([A-Za-z0-9_-]{1,128})\.html")
TITLE_PATH = re.compile(
    r"/titles/(?P<title>\d+)/[\w%-]+(?:/season/(?P<season>\d+)(?:/episode/(?P<episode>\d+))?)?/?"
)
SERVICE = re.compile(r"https://lazyus-egydead-catalogue\.[a-z0-9-]+\.workers\.dev")
EXTRA_ROWS = 6


def _service_read(path, endpoint, token):
    """The private service returns only public metadata, never upstream HTML or cookies."""
    if not SERVICE.fullmatch(endpoint):
        raise CatalogueUnavailable("Invalid catalogue configuration")
    try:
        for attempt in range(2):
            try:
                response = httpx.post(
                    endpoint + "/v1/catalogue", json={"path": path},
                    headers={"Authorization": "Bearer " + token},
                    follow_redirects=False, timeout=httpx.Timeout(8, connect=3),
                )
                break
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError):
                if attempt:
                    raise
        if response.status_code == 410:
            raise CatalogueNotFound("EgyDead listing not found")
        if response.status_code != 200:
            logging.getLogger(__name__).warning("EgyDead catalogue returned HTTP %d", response.status_code)
            raise CatalogueUnavailable("EgyDead catalogue unavailable")
        result = response.json()
        if isinstance(result, dict):
            return result
    except (httpx.HTTPError, ValueError) as exc:
        raise CatalogueUnavailable("EgyDead catalogue unavailable") from exc
    raise CatalogueUnavailable("Invalid catalogue response")


def owns(url):
    return on_site(url, ORIGINS)


def _loader(url, kind):
    if not owns(url):
        raise CatalogueUnavailable("Invalid EgyDead website")
    endpoint = os.getenv("EGYDEAD_CATALOGUE_URL", "").rstrip("/")
    token = os.getenv("EGYDEAD_CATALOGUE_TOKEN")
    if endpoint and token and kind in {"channel", "search", "title", "season", "episode"}:
        return _service_read(urlsplit(url).path, endpoint, token)
    soup = page(url, ORIGINS)
    for script in soup.find_all("script", src=False):
        match = re.match(r"\s*window\.bootstrapData\s*=\s*", script.string or "")
        if not match:
            continue
        try:
            data, _ = json.JSONDecoder().raw_decode(script.string, match.end())
            payload = data["loaders"][kind + "Page"]
            if isinstance(payload, dict):
                return payload
        except (ValueError, KeyError, TypeError):
            break
    raise CatalogueUnavailable("EgyDead page data unavailable")


def _title_page(url, kind):
    if not owns(url):
        raise CatalogueUnavailable("Invalid EgyDead website")
    parts = urlsplit(url)
    path = TITLE_PATH.fullmatch(parts.path)
    if not path or parts.query or parts.fragment:
        raise CatalogueUnavailable("Invalid EgyDead title")
    route = "episode" if path["episode"] else "season" if path["season"] else "title"
    if route != kind:
        raise CatalogueUnavailable("Invalid EgyDead page type")
    data = _loader(url, kind)
    if str((data.get("title") or {}).get("id")) != path["title"]:
        raise CatalogueUnavailable("EgyDead returned a different title")
    if kind == "season":
        season = data.get("season") or {}
        if (str(season.get("number")) != path["season"] or
                str(season.get("title_id", path["title"])) != path["title"]):
            raise CatalogueUnavailable("EgyDead returned a different season")
    if kind == "episode":
        ep = data.get("episode") or {}
        if (str(ep.get("title_id", path["title"])) != path["title"]
                or str(ep.get("season_number")) != path["season"]
                or str(ep.get("episode_number")) != path["episode"]):
            raise CatalogueUnavailable("EgyDead returned a different episode")
    return data


def _name(title):
    # The catalogue puts release information on both sides of its display title.
    name = (title.get("name") or "").strip()
    name = re.sub(r"^(?:(?:HD|4K)\s*-\s*|متر[جح]م\s+|فيلم\s+|مسلسل\s+)+", "", name, flags=re.I)
    name = re.sub(r"(?:\s+(?:فيلم|مسلسل|مترجم))+$", "", name)
    return name.removesuffix(f" {title.get('year')}").strip()


def _poster(record):
    raw = record.get("poster")
    if isinstance(raw, str) and re.fullmatch(r"/?storage/title-posters/[\w-]+\.(?:jpe?g|webp|png)", raw, re.I):
        return BASE + "/" + raw.lstrip("/")
    url = player_url(raw, BASE)
    if url.startswith("https://image.tmdb.org/t/p/original/"):
        return url.replace("/original/", "/w342/", 1)
    return url


def search(query):
    query = query.strip()
    if query in ("", ".", ".."):
        return []
    if query.lower().startswith(("https://", "http://")):
        return _from_link(query)
    matches = _search_titles(query)
    if matches:
        return matches

    # The provider indexes title names, so "Prison Break S01E02" can miss
    # even when both the series and the individual episode are published.
    prefix = TITLE_PREFIX.match(query)
    title = query[prefix.end():] if prefix else query
    kind = None
    if prefix:
        kind = "movie" if prefix[1].casefold() in ("movie", "فيلم") else "series"
    season = SEASON_SUFFIX.search(title)
    suffix = season or EPISODE_SUFFIX.search(title)
    if suffix:
        title, kind = title[:suffix.start()].strip(), "series"
    if not kind or title in ("", ".", ".."):
        return []
    matches = [item for item in _search_titles(title) if item["type"] == kind]
    if not season:
        return matches
    candidates = [item for item in matches if item["name"].casefold() == title.casefold()] or matches
    if len(candidates) != 1:
        return matches
    number = int(season[1]) if season[1].isdecimal() else SEASON_NAMES[season[1]]
    link = f"{candidates[0]['url']}/season/{number}"
    if season[2]:
        link += f"/episode/{int(season[2])}"
    try:
        return _from_link(link) + matches
    except CatalogueUnavailable:
        return matches


def _search_titles(query):
    data = _loader(f"{BASE}/search/{quote(query, safe='')}", "search")
    if not isinstance(data.get("results"), list):
        raise CatalogueUnavailable("Invalid EgyDead results")
    return cards(data["results"])


def _from_link(query):
    """Use a provider URL directly, even when the title falls outside the search results."""
    if not owns(query):
        return []
    path = quote(unquote(urlsplit(query).path).rstrip("/"), safe="/")
    match = TITLE_PATH.fullmatch(path)
    if not match:
        return []
    url = BASE + path
    kind = "episode" if match["episode"] else "season" if match["season"] else "title"
    data = _title_page(url, kind)
    items = cards([data["title"]])
    if not items:
        return []
    item = items[0]
    item["url"] = url
    if kind != "title":
        item["type"] = kind
        item["name"] += f" · Season {match['season']}"
        if kind == "episode":
            item["name"] += f" · Episode {match['episode']}"
            item["poster"] = item["poster"] or _poster(data["episode"])
    return [item]


def cards(records):
    results = {}
    for title in records:
        if not isinstance(title, dict) or title.get("model_type") != "title":
            continue
        number = title.get("id")
        if not title.get("year") and title.get("release_date"):
            title = {**title, "year": title["release_date"][:4]}
        name = _name(title)
        if not name or not isinstance(number, int):
            continue
        slug = re.sub(r"[^\w]+", "-", name.lower()).strip("-") or str(number)
        results[number] = {
            "name": name, "url": f"{BASE}/titles/{number}/{quote(slug)}",
            "poster": _poster(title), "year": str(title.get("year") or ""),
            "type": "series" if title.get("is_series") else "movie", "source": "egydead",
        }
    return list(results.values())


def homepage():
    """Read the publisher's ranked and recently added titles in one request."""
    data = _loader(BASE + "/", "channel")
    sections = {}
    for section in data["channel"]["content"]["data"]:
        key = section.get("slug")
        if key not in {"trending", "Movies", "series"}:
            continue
        picks = []
        for record in section["content"]["data"][:20]:
            if not isinstance(record, dict) or not isinstance(record.get("name"), str) or camera_release(record):
                continue
            for card in cards([record]):
                card["backdrop"] = player_url(record.get("backdrop"), BASE)
                card["summary"] = record.get("description")
                card["runtime"] = record.get("runtime")
                picks.append(card)
        sections[key] = picks
    rows = (sections.get(key, []) for key in ("trending", "Movies", "series"))
    return [item for group in zip_longest(*rows) for item in group if item]


def seasons(url):
    return listing(url, "seasons")["seasons"]


def _season_link(url, number):
    return {"name": f"Season {number}", "season_number": number, "url": f"{url.rstrip('/')}/season/{number}"}


def season_links(url, data):
    title_id = data["title"]["id"]
    entries = {}
    for season in (data.get("seasons") or {}).get("data", []):
        n = season.get("number")
        if not isinstance(n, int) or n < 0 or season.get("title_id", title_id) != title_id:
            continue
        entries[n] = _season_link(url, n)
    return [entries[n] for n in sorted(entries)]


def episodes(url):
    return listing(url, "episodes")["episodes"]


def _episode_link(url, ep):
    number = ep["episode_number"]
    return {"name": ep.get("name") or f"Episode {number}", "episode": number, "poster": _poster(ep),
            "url": f"{url.rstrip('/')}/episode/{number}", "type": "episode"}


def episode_links(url, data, number):
    items = {}
    for ep in (data.get("episodes") or {}).get("data", []):
        n = ep.get("episode_number")
        if (ep.get("season_number") != number or not isinstance(n, int)
                or ep.get("title_id", data["title"]["id"]) != data["title"]["id"]):
            continue
        items[n] = _episode_link(url, ep)
    return [items[n] for n in sorted(items)]


def _extra_row(url, collection, number):
    """A count can include an unreleased episode. Only add verified public pages."""
    try:
        if collection == "seasons":
            season_url = f"{url.rstrip('/')}/season/{number}"
            _title_page(season_url, "season")
            return _season_link(url, number)
        episode_url = f"{url.rstrip('/')}/episode/{number}"
        data = _title_page(episode_url, "episode")
        if playback(episode_url, data, "episode")["servers"]:
            return _episode_link(url, data["episode"])
    except CatalogueNotFound:
        pass
    return None


def listing(url, collection, offset=0):
    """Fill paginated lists from the provider's numbered pages, a small batch at a time."""
    if collection not in ("seasons", "episodes") or offset < 0 or offset % EXTRA_ROWS:
        raise CatalogueUnavailable("Invalid catalogue page")
    if collection == "seasons":
        data = _title_page(url, "title")
        initial = season_links(url, data)
        total = (data.get("seasons") or {}).get("total") or data["title"].get("seasons_count")
        key = "season_number"
    else:
        data = _title_page(url, "season")
        initial = episode_links(url, data, data["season"]["number"])
        total = (data.get("episodes") or {}).get("total") or data["season"].get("episodes_count")
        key = "episode"
    rows = [] if offset else initial.copy()
    result = {collection: rows}
    block = data.get(collection) or {}
    if not block.get("next_page") or not isinstance(total, int) or total <= len(initial):
        return result
    present = {item[key] for item in initial}
    if offset >= total or total > 100000:
        raise CatalogueUnavailable("Invalid catalogue page")
    missing = (n for n in range(1, total + 1) if n not in present)
    batch = list(islice(missing, offset, offset + EXTRA_ROWS + 1))
    if len(batch) > EXTRA_ROWS:
        result["next_offset"] = offset + EXTRA_ROWS
    if batch:
        with ThreadPoolExecutor(max_workers=3) as pool:
            extra = [pool.submit(_extra_row, url, collection, n) for n in batch[:EXTRA_ROWS]]
            for job in extra:
                try:
                    row = job.result()
                except CatalogueUnavailable:
                    # Keep the verified rows. A failed lookup is not the end of the list.
                    result.update(next_offset=offset, partial=True)
                    continue
                if row:
                    rows.append(row)
        rows.sort(key=lambda item: item[key])
    return result


def is_playlist_host(url):
    return bool(re.fullmatch(r"https://[a-zA-Z0-9-]+\.egybestvid\.com/.*", url))


def public_playlist(embed_url):
    """Read the advertised master playlist, retaining all available qualities."""
    if not EMBED_URL.fullmatch(embed_url):
        raise CatalogueUnavailable("Invalid EgyBestVid embed")
    soup = page(embed_url, {"https://egybestvid.com"})
    for script in soup.find_all("script", src=False):
        match = re.search(
            r'''["']?\bsources["']?\s*:\s*\[\s*\{\s*["']?file["']?\s*:\s*["']'''
            r'''(https://[a-zA-Z0-9-]+\.egybestvid\.com/[^'"\s]+\.m3u8(?:\?[^'"\s]*)?)["']''',
            script.string or "",
        )
        if match:
            return match[1]
    raise CatalogueUnavailable("No playlist was published for this video")


def watch(url):
    kind = "episode" if "/episode/" in url else "title"
    data = _title_page(url, kind)
    return playback(url, data, kind)


def playback(url, data, kind):
    title = _name(data["title"])
    entry = data[kind]
    if kind == "episode":
        title += f' · S{entry["season_number"]} E{entry["episode_number"]}'
    servers = {}
    for video in entry.get("videos") or []:
        if (video.get("category") != "full" or video.get("approved") is not True
                or video.get("title_id") != data["title"]["id"]
                or (kind == "title" and video.get("episode_id") is not None)
                or (kind == "episode" and video.get("episode_id") != entry["id"])):
            continue
        link = player_url(video.get("src"), url)
        if link:
            servers[link] = {"url": link, "name": urlsplit(link).hostname}
    return {"title": title, "servers": list(servers.values()), "downloads": []}

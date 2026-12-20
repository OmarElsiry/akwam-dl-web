"""EgyDead.ca publishes search, title and episode data in its HTML page loaders."""
import json
import re
from urllib.parse import quote, urlsplit

from .public_catalogue import CatalogueUnavailable, on_site, page, player_url

BASE = "https://egydead.ca"
ORIGINS = {BASE, "https://www.egydead.ca"}
EMBED_URL = re.compile(r"https://egybestvid\.com/embed-([A-Za-z0-9_-]{1,128})\.html")
TITLE_PATH = re.compile(
    r"/titles/(?P<title>\d+)/[\w%-]+(?:/season/(?P<season>\d+)(?:/episode/(?P<episode>\d+))?)?/?"
)


def owns(url):
    return on_site(url, ORIGINS)


def _loader(url, kind):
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
    parts = urlsplit(url)
    path = TITLE_PATH.fullmatch(parts.path)
    if not owns(url) or not path or parts.query or parts.fragment:
        raise CatalogueUnavailable("Invalid EgyDead title")
    route = "episode" if path["episode"] else "season" if path["season"] else "title"
    if route != kind:
        raise CatalogueUnavailable("Invalid EgyDead page type")
    data = _loader(url, kind)
    if str(data.get("title", {}).get("id")) != path["title"]:
        raise CatalogueUnavailable("EgyDead returned a different title")
    if kind == "season" and str(data.get("season", {}).get("number")) != path["season"]:
        raise CatalogueUnavailable("EgyDead returned a different season")
    if kind == "episode":
        ep = data.get("episode", {})
        if (str(ep.get("season_number")) != path["season"]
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
    if query in (".", ".."):
        return []
    data = _loader(f"{BASE}/search/{quote(query, safe='')}", "search")
    if not isinstance(data.get("results"), list):
        raise CatalogueUnavailable("Invalid EgyDead results")
    return cards(data["results"])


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


def seasons(url):
    data = _title_page(url, "title")
    return season_links(url, data)


def season_links(url, data):
    numbers = {s["number"] for s in (data.get("seasons") or {}).get("data", [])
               if isinstance(s.get("number"), int)}
    return [{"name": f"Season {n}", "season_number": n, "url": f"{url.rstrip('/')}/season/{n}"}
            for n in sorted(numbers)]


def episodes(url):
    data = _title_page(url, "season")
    return episode_links(url, data, data["season"]["number"])


def episode_links(url, data, number):
    items = {}
    for ep in (data.get("episodes") or {}).get("data", []):
        n = ep.get("episode_number")
        if ep.get("season_number") != number or not isinstance(n, int):
            continue
        items[n] = {"name": ep.get("name") or f"Episode {n}", "episode": n, "poster": _poster(ep),
                    "url": f"{url.rstrip('/')}/episode/{n}", "type": "episode"}
    return [items[n] for n in sorted(items)]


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
        if (video.get("category") != "full" or not video.get("approved")
                or video.get("title_id") != data["title"]["id"]
                or (kind == "episode" and video.get("episode_id") != entry["id"])):
            continue
        link = player_url(video.get("src"), url)
        if link:
            servers[link] = {"url": link, "name": urlsplit(link).hostname}
    return {"title": title, "servers": list(servers.values()), "downloads": []}

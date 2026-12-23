"""Shahid4u's public WordPress catalogue, episode indexes and host choices."""
import re
from urllib.parse import quote_plus, urlsplit

from . import shahid4u_fans as fans
from .provider_links import card_poster, web_link
from .public_catalogue import CatalogueUnavailable, on_site, page, player_url

BASE = "https://shfu.cam"
ORIGINS = {BASE}
TITLE_PATH = re.compile(r"/(?:film-|episode-|anime-|series/)[\w%-]+/?")
HOST_NAMES = {"uqload": "Uqload", "voe": "Voe", "vinovo": "Vinovo", "playmogo": "Playmogo"}


def owns(url):
    return on_site(url, ORIGINS) or fans.owns(url)


def _title_link(raw, base=BASE):
    target = web_link(raw, base)
    parts = urlsplit(target)
    if on_site(target, ORIGINS) and TITLE_PATH.fullmatch(parts.path) and not (parts.query or parts.fragment):
        return target
    return ""


def search(query):
    if fans.owns(query):
        return fans.search(query)
    try:
        return _search(query)
    except CatalogueUnavailable:
        return fans.search(query)


def _search(query):
    url = f"{BASE}/?s={quote_plus(query)}"
    soup = page(url, ORIGINS)
    if not soup.select_one("main [data-archive-grid], main .ay-empty-state"):
        raise CatalogueUnavailable("Invalid Shahid4u search page")
    items = {}
    for card in soup.select("[data-archive-grid] .ay-card-media[href]"):
        target = _title_link(card["href"], url)
        name = (card.get("aria-label") or card.parent.get("data-title") or "").strip()
        if not target or not name:
            continue
        if "/series/" in target:
            kind = "series"
        elif "/episode-" in target or "الحلقة" in name:
            kind = "episode"
        else:
            kind = "movie"
        items[target] = {"name": name, "url": target, "poster": card_poster(card, url),
                         "type": kind, "source": "sahid4u"}
    return list(items.values())


def _series_page(url):
    if not _title_link(url) or "/series/" not in url:
        raise CatalogueUnavailable("Invalid Shahid4u series")
    return page(url, ORIGINS)


def seasons(url):
    if fans.owns(url):
        return fans.seasons(url)
    soup = _series_page(url)
    items = []
    for a in soup.select(".shahid4u-series-seasons a[href]"):
        link = _title_link(a["href"], url)
        n = a.find("strong")
        if link and "/series/" in link:
            number = int(n.text.strip()) if n and n.text.strip().isdecimal() else len(items) + 1
            items.append({"name": f"Season {number}", "season_number": number, "url": link})
    if not items and soup.select_one(".shahid4u-series-episodes-panel a[href]"):
        return [{"name": "Episodes", "url": url}]
    return items


def episodes(url):
    if fans.owns(url):
        return fans.episodes(url)
    soup = _series_page(url)
    items = {}
    for a in soup.select(".shahid4u-series-episodes-panel a[href]"):
        link = _title_link(a["href"], url)
        n = a.find("strong")
        if link and n and n.text.strip().isdecimal():
            number = int(n.text.strip())
            items[link] = {"name": a.get("title") or f"Episode {number}", "episode": number,
                           "type": "episode", "url": link}
    return sorted(items.values(), key=lambda e: e["episode"])


def _host_key(url):
    parts = urlsplit(url)
    # The publisher labels qualities on /d/<id> and uses /embed-<id> or /e/<id> to watch.
    return parts.hostname, parts.path.rstrip("/").split("/")[-1].removeprefix("embed-")


def _host_name(url):
    host = urlsplit(url).hostname
    return HOST_NAMES.get(host.split(".")[0], host)


def _downloads(target):
    downloads = {}
    try:
        soup = page(target, ORIGINS)
        for a in soup.select("a.shahid4u-download-server-card[href]"):
            url = player_url(a["href"], target)
            if not url:
                continue
            label = a.select_one(".shahid4u-download-server-quality")
            match = re.search(r"\b(\d{3,4})p?\b", label.get_text(strip=True)) if label else None
            downloads[url] = {"url": url, "name": _host_name(url), "quality": match[1] + "p" if match else ""}
    except CatalogueUnavailable:
        pass
    return list(downloads.values()) or [{"name": "Download page", "url": target}]


def _slug(url):
    if not _title_link(url) or "/series/" in url:
        raise CatalogueUnavailable("Invalid Shahid4u title")
    return urlsplit(url).path.strip("/")


def info(url):
    if fans.owns(url):
        return fans.info(url)
    if not _title_link(url):
        raise CatalogueUnavailable("Invalid Shahid4u title")
    soup = page(url, ORIGINS)
    slug = urlsplit(url).path.strip("/")
    return {
        "title": soup.title.get_text(strip=True) if soup.title else "",
        "watch_url": f"{BASE}/watch/{slug}/servers/" if soup.select_one(".shahid4u-watch-action") else None,
        "download_url": f"{BASE}/download/{slug}/" if soup.select_one(".shahid4u-download-action") else None,
    }


def episode_series_info(url):
    if fans.owns(url):
        return fans.episode_series_info(url)
    _slug(url)
    soup = page(url, ORIGINS)
    current = soup.select_one(".shahid4u-single-seasons a.is-current[href]")
    link = _title_link(current["href"], url) if current else ""
    if not link or "/series/" not in link:
        return {"series": None, "season": None}
    title = soup.select_one("#ay-episodes-list h2 small")
    return {"series": {"name": title.get_text(" ", strip=True) if title else "Series", "url": link},
            "season": {"name": current.get_text(" ", strip=True), "url": link}}


def servers(url):
    return watch(url)["servers"]


def watch(url):
    if fans.owns(url):
        return fans.watch(url)
    slug = _slug(url)
    target = f"{BASE}/watch/{slug}/servers/"
    soup = page(target, ORIGINS)
    if not soup.select_one(".shahid4u-watch-grid"):
        raise CatalogueUnavailable("Invalid Shahid4u watch page")
    download_url = f"{BASE}/download/{slug}/"
    downloads = _downloads(download_url) if any(
        web_link(a["href"], target) == download_url for a in soup.select("main a[href]")
    ) else []
    quality = {_host_key(d["url"]): d.get("quality") for d in downloads}
    servers = {}
    for element in soup.select("#ayWatchServers [data-server-url], .shahid4u-watch-grid iframe[src]"):
        src = player_url(element.get("data-server-url") or element.get("src"), target)
        if not src or src in servers:
            continue
        name = _host_name(src)
        if resolution := quality.get(_host_key(src)):
            name += " · " + resolution
        servers[src] = {"url": src, "name": name}
    return {"title": soup.title.get_text(strip=True) if soup.title else "",
            "servers": list(servers.values()), "downloads": downloads}

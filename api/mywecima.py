"""Wecima-branded catalogues with public PHP search, season tabs and player lists."""
import re
from urllib.parse import quote_plus, urlsplit

from bs4 import BeautifulSoup

from .provider_links import card_poster, web_link
from .public_catalogue import CatalogueUnavailable, on_site, page, player_url
from .release_quality import camera_badge

ORIGINS = ("https://mywecima1.homes", "https://wemycima1.living")
# Saved titles use the same video IDs at the new catalogue addresses.
PREVIOUS = {
    "https://myweciima.cam": ORIGINS[0], "https://mywecima1.cam": ORIGINS[0],
    "https://wemycima1.cam": ORIGINS[1],
    "https://myweecima.boats": ORIGINS[0], "https://myweecima.site": ORIGINS[0],
    "https://wemycimaa.lifestyle": ORIGINS[1], "https://wemycimaa.pics": ORIGINS[1],
}
TABS = {"new": "newvideos", "movies": "movies", "series": "all-series",
        "episodes": "episodes", "trends": "topvideos"}
CATEGORIES = {
    "foreign-movies": "foreign-films", "arabic-movies": "arabic-movies",
    "indian-movies": "indian-movies", "turkish-movies": "turkish-films",
    "anime-movies": "anime-and-cartoon-movies", "foreign-series": "foreign-tv-series",
    "arabic-series": "arabic-tv-series", "indian-series": "indian-tv-series",
    "asian-series": "asian-dramas", "turkish-series": "turkish-series",
    "anime-series": "anime-and-cartoons", "tv-shows": "tv-programs",
}


def owns(url):
    return on_site(url, ORIGINS) or on_site(url, PREVIOUS)


def _watch_link(raw, base):
    link = web_link(raw, base)
    parts = urlsplit(link)
    if (owns(link) and parts.path == "/watch.php" and not parts.fragment
            and re.fullmatch(r"vid=[a-zA-Z0-9_-]{1,64}", parts.query)):
        origin = f"https://{parts.netloc}"
        return PREVIOUS.get(origin, origin) + "/watch.php?" + parts.query
    return ""


def _kind(name):
    if re.search(r"الحلق[ةه]|\bepisode\b", name, re.I):
        return "episode"
    if re.search(r"مسلسل|الموسم|\b(?:season|series)\b", name, re.I):
        return "series"
    return "movie"


def _grid(url, *, is_search=False, kind=None):
    soup = page(url, ORIGINS)
    grid = soup.select_one("#pm-grid")
    if not grid and soup.select_one("h1") and soup.find("p", string=re.compile("لا توجد اى ملفات")):
        return []
    if not grid or (is_search and not soup.select_one("h1 mark")):
        raise CatalogueUnavailable("Invalid Wecima listing")
    items = {}
    for card in grid.select(".pm-video-thumb"):
        if not is_search and camera_badge(card):
            continue
        link = card.select_one('a[href*="watch.php?vid="][title]')
        if not link:
            continue
        target = _watch_link(link["href"], url)
        name = link["title"].strip()
        if name and target:
            items[target] = {"name": name, "url": target, "poster": card_poster(card, url),
                             "type": kind or _kind(name), "source": "wecima"}
            duration = card.select_one(".pm-label-duration")
            if duration:
                items[target]["duration"] = duration.get_text(strip=True)
    return list(items.values())


def search(query):
    available = False
    for origin in ORIGINS:
        try:
            results = _grid(f"{origin}/search.php?keywords={quote_plus(query)}", is_search=True)
        except CatalogueUnavailable:
            continue
        available = True
        if results:
            return results
    if not available:
        raise CatalogueUnavailable("Wecima search unavailable")
    return []


def browse(tab="new"):
    kind = {"movies": "movie", "series": "series", "episodes": "episode"}.get(tab)
    return _grid(f"{ORIGINS[0]}/{TABS.get(tab, 'newvideos')}.php", kind=kind)


def category(slug, number=1):
    url = f"{ORIGINS[0]}/category.php?cat={CATEGORIES[slug]}"
    if number and number > 1:
        url += f"&page={number}&order=DESC"
    return _grid(url)


def _seasons(soup, url):
    # The tab id is its position, not the season number (e.g. Season1 can be S2).
    labels = {}
    for button in soup.select(".tablinks[onclick]"):
        tab = re.search(r"Season\d+", button["onclick"])
        number = re.search(r"\d+", button.get_text(strip=True))
        if tab and number:
            labels[tab[0]] = int(number[0])
    seasons = []
    for tab in soup.select('.tabcontent[id^="Season"]'):
        number = labels.get(tab["id"], len(seasons) + 1)
        episodes = {}
        for link in tab.select("a[href]"):
            target = _watch_link(link["href"], url)
            name = link.get("title") or link.get_text(" ", strip=True)
            match = re.search(r"\d+", link.get_text(" ", strip=True))
            if target and match:
                episodes[target] = {"name": name, "episode": int(match[0]), "url": target, "type": "episode"}
        if episodes:
            seasons.append({"name": f"Season {number}", "season_number": number,
                            "episodes": sorted(episodes.values(), key=lambda e: e["episode"])})
    return sorted(seasons, key=lambda s: s["season_number"])


def series(url):
    url = _watch_link(url, url)
    if not url:
        raise CatalogueUnavailable("Invalid Wecima series")
    seasons = _seasons(page(url, ORIGINS), url)
    return {"post_id": url, "seasons": seasons, "episodes": seasons[0]["episodes"] if len(seasons) == 1 else []}


def episodes(url, number):
    for season in series(url)["seasons"]:
        if season["season_number"] == number:
            return season["episodes"]
    return []


def _downloads(soup, url):
    anchor = soup.select_one('a[href*="downloads.php?vid="]')
    if not anchor:
        return []
    target = web_link(anchor["href"], url)
    if target != url.replace("/watch.php?", "/downloads.php?"):
        return []
    downloads = {}
    try:
        download_page = page(target, ORIGINS)
        for link in download_page.select(".downloadlist a[href]"):
            href = player_url(link["href"], target)
            if href:
                downloads[href] = {"name": link.get_text(" ", strip=True) or urlsplit(href).hostname,
                                   "url": href}
    except CatalogueUnavailable:
        pass  # A download page failure does not invalidate the player's links.
    return list(downloads.values()) or [{"name": "Download page", "url": target}]


def watch(url):
    url = _watch_link(url, url)
    if not url:
        raise CatalogueUnavailable("Invalid Wecima title")
    soup = page(url.replace("/watch.php?", "/play.php?"), ORIGINS)
    title = soup.select_one('meta[property="og:title"][content]')
    if not title:
        raise CatalogueUnavailable("Invalid Wecima watch page")
    servers = {}
    for item in soup.select(".list_servers [data-embed]"):
        raw = item["data-embed"].strip()
        if raw.startswith("<"):
            frame = BeautifulSoup(raw, "html.parser").select_one("iframe[src]")
            raw = frame["src"] if frame else ""
        link = player_url(raw, url)
        if link:
            servers[link] = {"name": item.get_text(" ", strip=True) or urlsplit(link).hostname, "url": link}
    return {"title": title["content"], "servers": list(servers.values()), "downloads": _downloads(soup, url)}

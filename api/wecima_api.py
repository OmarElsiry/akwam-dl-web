import base64
import json
import re
from urllib.parse import quote_plus, urlsplit

import requests as _req
from bs4 import BeautifulSoup

from .provider_links import log_provider_failure, download_links, web_link

BASE = "https://wecima.tips"
LEGACY_HOSTS = {"wecima.cx", "wecima.click"}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Referer": BASE + "/",
    "Origin": BASE,
}


class WecimaUnavailable(RuntimeError):
    """The provider did not return the requested content."""


def _decode_url(data: str, page_url: str = BASE) -> str | None:
    """Decode Wecima's base64-encoded URL."""
    if not data:
        return None
    if data.startswith(('https://', 'http://', '//', '/')):
        return web_link(data, page_url) or None
    # Some pages omit the base64 prefix. A successful UTF-8 decode is
    # insufficient by itself, since a wrong prefix can also leave valid text.
    for encoded in (data, 'aHR0c' + data, 'aHR0c' + data.replace('+', ''),
                    'aHR0cHM6Ly8' + data, 'aHR0cDovLw' + data):
        try:
            raw = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)).decode()
            if raw.startswith(('https://', 'http://', '//')):
                return web_link(raw, page_url) or None
        except (ValueError, UnicodeError):
            continue
    return None


def _response_text(response: _req.Response) -> str | None:
    response.raise_for_status()
    if response.headers.get("cf-mitigated") == "challenge" or response.is_redirect:
        return None
    markup = response.content.decode("utf-8", errors="replace")
    return None if re.search(r'<title>\s*Just a moment\.\.\.\s*</title>', markup, re.I) else markup


def _fetch(url: str, **kw) -> str | None:
    kw.setdefault("headers", HEADERS)
    kw.setdefault("timeout", 12)
    try:
        return _response_text(_req.get(url, **kw))
    except _req.RequestException as exc:
        log_provider_failure('Wecima', error=exc)
        return None


def _page(url: str, operation: str) -> str:
    html = _fetch(url)
    if not html:
        raise WecimaUnavailable(f"Wecima {operation} is unavailable")
    return html


def _post_form(url: str, form: dict) -> str | None:
    h = {**HEADERS, "Content-Type": "application/x-www-form-urlencoded",
         "X-Requested-With": "XMLHttpRequest"}
    try:
        r = _req.post(url, data=form, headers=h, timeout=12, allow_redirects=False)
        return _response_text(r)
    except _req.RequestException as exc:
        log_provider_failure('Wecima', error=exc)
        return None


# ──────────────────────────────────────────────
#  Search
# ──────────────────────────────────────────────

def search(query: str) -> list[dict]:
    """AJAX search — POST /search  (q=…)  → JSON."""
    raw = _post_form(BASE + "/search", {"q": query})
    if not raw:
        return _search_fallback(query)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return _search_fallback(query)

    results = []
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return _search_fallback(query)
    for item in payload["results"]:
        if not isinstance(item, dict):
            continue
        slug = item.get("slug")
        title = item.get("title")
        if not isinstance(slug, str) or not slug or not isinstance(title, str) or not title.strip():
            continue
        kind = {"1": "series", "true": "series", "2": "episode"}.get(
            str(item.get("istv", 0)).lower(), "movie")
        results.append({
            "name": title.strip(),
            "url": f"{BASE}/{'series' if kind == 'series' else 'watch'}/{slug}",
            "slug": slug,
            "year": str(item.get("year") or "").strip("()"),
            "poster": _poster_url(item.get("image"), BASE) or _poster_url(item.get("poster"), BASE),
            "type": kind,
            "source": "wecima",
        })
    if payload["results"] and not results:
        return _search_fallback(query)
    return results


def _search_fallback(query: str) -> list[dict]:
    url = f"{BASE}/?s={quote_plus(query)}"
    html = _page(url, "search")
    items = _parse_grid_items(html, url)
    if "Wecima-Card" in html:
        # The current homepage may ignore the legacy ?s= parameter.
        terms = query.casefold().split()
        items = [item for item in items if all(t in item["name"].casefold() for t in terms)]
        if not items:
            raise WecimaUnavailable("Wecima returned its homepage instead of search results")
    return items


# ──────────────────────────────────────────────
#  Homepage / Category listing
# ──────────────────────────────────────────────

CATEGORIES = [
    {"slug": "foreign-movies",      "name": "Foreign Movies",      "type": "movie"},
    {"slug": "arabic-movies",       "name": "Arabic Movies",       "type": "movie"},
    {"slug": "indian-movies",       "name": "Indian Movies",       "type": "movie"},
    {"slug": "asian-movies",        "name": "Asian Movies",        "type": "movie"},
    {"slug": "turkish-movies",      "name": "Turkish Movies",      "type": "movie"},
    {"slug": "anime-movies",        "name": "Anime Movies",        "type": "movie"},
    {"slug": "dubbed-movies",       "name": "Dubbed Movies",       "type": "movie"},
    {"slug": "foreign-series",      "name": "Foreign Series",      "type": "series"},
    {"slug": "arabic-series",       "name": "Arabic Series",       "type": "series"},
    {"slug": "indian-series",       "name": "Indian Series",       "type": "series"},
    {"slug": "asian-series",        "name": "Asian Series",        "type": "series"},
    {"slug": "turkish-series",      "name": "Turkish Series",      "type": "series"},
    {"slug": "anime-series",        "name": "Anime Series",        "type": "series"},
    {"slug": "tv-shows",            "name": "TV Shows",            "type": "series"},
    {"slug": "wwe-shows",           "name": "WWE Shows",           "type": "series"},
    {"slug": "ramadan-series-2026", "name": "Ramadan Series 2026", "type": "series"},
    {"slug": "ramadan-series-2025", "name": "Ramadan Series 2025", "type": "series"},
    {"slug": "ramadan-series-2024", "name": "Ramadan Series 2024", "type": "series"},
]


def get_categories() -> list[dict]:
    return CATEGORIES


def get_category_items(slug: str, page: int = 1) -> list[dict]:
    """Browse a category (paginated)."""
    if page <= 1:
        url = f"{BASE}/category/{slug}/"
    else:
        url = f"{BASE}/category/{slug}/page/{page}/"
    return _parse_grid_items(_page(url, "category"), url)


def get_homepage_tab(tab: str = "new") -> list[dict]:
    """Homepage tabs: 'new' (default), 'movies', 'series', 'episodes'."""
    paths = {"movies": "/movies", "series": "/seriestv", "episodes": "/seriestv/episodes"}
    url = BASE + paths.get(tab, "/")
    return _parse_grid_items(_page(url, "homepage"), url)


def _canonical_url(raw: str, page_url: str = BASE) -> str:
    url = web_link(raw, page_url)
    parts = urlsplit(url)
    if parts.hostname in LEGACY_HOSTS:
        return BASE + parts._replace(scheme="", netloc="").geturl()
    return url


def _poster_url(value, page_url: str) -> str:
    if isinstance(value, list):
        for candidate in value:
            url = _poster_url(candidate, page_url)
            if url:
                return url
        return ""
    if isinstance(value, dict):
        value = value.get("url") or value.get("contentUrl")
    return _canonical_url(value, page_url) if isinstance(value, str) else ""


def _parse_grid_items(html: str, page_url: str = BASE) -> list[dict]:
    """Parse Wecima listing cards and their lazy-loaded images."""
    items = []
    seen = set()
    soup = BeautifulSoup(html, "html.parser")
    for card in soup.select(".GridItem, .Wecima-Card"):
        title = card.select_one("h2, .Wecima-Card__title")
        link = card.select_one("a[href]")
        if title is None or link is None:
            continue
        href = _canonical_url(link["href"], page_url)
        if not href or href in seen:
            continue

        year_element = title.select_one(".year")
        year = ""
        if year_element:
            match = re.search(r"\b\d{4}\b", year_element.get_text())
            year = match.group() if match else ""
            year_element.decompose()
        name = title.get_text(" ", strip=True)
        if not name:
            continue

        poster = ""
        for selector, attr in (
            ("[data-src]", "data-src"),
            ("[data-lazy-src]", "data-lazy-src"),
            ('[itemprop="thumbnailUrl"][content]', "content"),
            ("img[src]", "src"),
        ):
            for element in card.select(selector):
                poster = _poster_url(element[attr], page_url)
                if poster:
                    break
            if poster:
                break
        if not poster:
            lazy = card.select_one("[data-lazy-style]")
            match = re.search(r"""url\(\s*['"]?([^'")]+)""", lazy["data-lazy-style"]) if lazy else None
            if match:
                poster = _poster_url(match[1].strip(), page_url)

        seen.add(href)
        items.append({
            "name": name,
            "url": href,
            "poster": poster,
            "year": year,
            "type": "series" if urlsplit(href).path.startswith("/series/") else "movie",
            "source": "wecima",
        })
    return items


# ──────────────────────────────────────────────
#  Watch page — Servers & Downloads
# ──────────────────────────────────────────────

def get_content_detail(url: str) -> dict:
    """Scrape a /watch/… page for servers + downloads + metadata."""
    url = _canonical_url(url)
    html = _page(url, "title page")

    metadata = _extract_metadata(html, url)
    servers = _extract_servers(html, url)
    downloads = _extract_downloads(html, url)

    return {"metadata": metadata, "servers": servers, "downloads": downloads}


def _extract_metadata(html: str, page_url: str = BASE) -> dict:
    meta = {}

    # JSON-LD
    ld_m = re.search(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
        html, re.DOTALL
    )
    if ld_m:
        try:
            ld = json.loads(ld_m.group(1))
        except json.JSONDecodeError:
            ld = {}
        if isinstance(ld, dict) and isinstance(ld.get("@graph"), list):
            # Wecima wraps the useful Movie/TVSeries schema in @graph.  Prefer
            # the entry carrying media metadata instead of the outer WebPage.
            candidates = [x for x in ld["@graph"] if isinstance(x, dict)]
            ld = next(
                (x for x in candidates if x.get("@type") in (
                    "Movie", "TVSeries", "TVEpisode", "VideoObject"
                )),
                next((x for x in candidates if x.get("numberOfEpisodes")), {}),
            )
        if isinstance(ld, dict):
            meta["name"] = ld.get("name", "")
            meta["description"] = ld.get("description", "")
            meta["duration"] = ld.get("duration", "")
            meta["datePublished"] = ld.get("datePublished", "")
            meta["numberOfSeasons"] = ld.get("numberOfSeasons")
            meta["numberOfEpisodes"] = ld.get("numberOfEpisodes")
            rating = ld.get("aggregateRating", {}) or {}
            if isinstance(rating, dict):
                meta["rating"] = rating.get("ratingValue", "")
                meta["ratingCount"] = rating.get("ratingCount", "")
            meta["image"] = _poster_url(ld.get("thumbnailUrl"), page_url) or _poster_url(ld.get("image"), page_url)
        elif isinstance(ld, list):
            for entry in ld:
                if isinstance(entry, dict) and entry.get("name"):
                    meta["name"] = entry.get("name", "")
                    meta["description"] = entry.get("description", "")
                    meta["duration"] = entry.get("duration", "")
                    break

    # <h1> fallback
    if not meta.get("name"):
        heading = BeautifulSoup(html, "html.parser").select_one("h1.Hero__title, h1")
        if heading:
            meta["name"] = heading.get_text(" ", strip=True)

    if not meta.get("image"):
        soup = BeautifulSoup(html, "html.parser")
        image = soup.select_one('meta[property="og:image"][content]')
        if image:
            meta["image"] = _poster_url(image["content"], page_url)

    return meta


# Preferred server order for Wecima: try 3, then 4, then 1, then 2.
SERVER_PRIORITY = {3: 0, 4: 1, 1: 2, 2: 3}


def _reorder_servers(servers: list[dict]) -> list[dict]:
    """Reorder servers by SERVER_PRIORITY (unrecognized keep original order)."""
    def rank(s: dict, idx: int) -> tuple[int, int]:
        m = re.search(r"Server\s*(\d+)", s.get("name", ""), re.IGNORECASE)
        num = int(m.group(1)) if m else None
        return (SERVER_PRIORITY.get(num, 99), idx)
    return [s for _, s in sorted(enumerate(servers), key=lambda t: rank(t[1], t[0]))]


def _extract_servers(html: str, page_url: str = BASE) -> list[dict]:
    """Extract streaming servers using multiple fallback patterns."""
    servers = []

    soup = BeautifulSoup(html, 'html.parser')
    seen = set()
    for element in soup.select('[data-url]'):
        if element.has_attr('data-href') or element.has_attr('download') or 'download-item' in element.get('class', []):
            continue
        url = _decode_url(element.get('data-url'), page_url)
        if not url or url in seen:
            continue
        label = element.find('strong')
        if not label and not element.has_attr('data-xpage') and element.name != 'btn':
            continue
        seen.add(url)
        servers.append({
            'name': label.get_text(' ', strip=True) if label else f'Server {len(servers)+1}',
            'url': url, 'xpage': element.get('data-xpage', ''),
        })

    if not servers:
        for attr in ("data-url", "data-href"):
            for element in soup.select(f"[{attr}]"):
                if element.has_attr("download"):
                    continue
                if {"download-item", "openLinkDown"}.intersection(element.get("class", [])):
                    continue
                raw = element[attr]
                if not re.fullmatch(r"[A-Za-z0-9+/_=-]+", raw):
                    continue
                url = _decode_url(raw, page_url)
                if url and url not in seen and "wecima" not in url:
                    seen.add(url)
                    servers.append({"name": f"Server {len(servers) + 1}", "url": url})
            if servers:
                break

    # ── Pattern 6: iframe src ──
    if not servers:
        for m in re.finditer(
            r'<iframe[^>]*src=["\'](https?://[^"\']+)["\']',
            html, re.IGNORECASE
        ):
            url = m.group(1)
            if 'wecima' not in url and 'google' not in url and 'facebook' not in url:
                servers.append({
                    "name": f"Server {len(servers) + 1}",
                    "url": url,
                })

    # ── Pattern 7: Direct .mp4/.m3u8 URLs in the HTML ──
    if not servers:
        for m in re.finditer(
            r'(https?://[^\s"\'<>]+\.(?:mp4|m3u8|mkv)[^\s"\'<>]*)',
            html
        ):
            url = m.group(1)
            if 'wecima' not in url:
                servers.append({
                    "name": f"Server {len(servers) + 1}",
                    "url": url,
                })
                break

    return _reorder_servers(servers)


def _extract_downloads(html: str, page_url: str = BASE) -> list[dict]:
    """Extract download links."""
    downloads = {}
    soup = BeautifulSoup(html, 'html.parser')
    for row in soup.select('.download-item[data-href], .openLinkDown[data-href]'):
        url = _decode_url(row['data-href'], page_url)
        if not url:
            continue
        info = {}
        for field in ('resolution', 'quality', 'size'):
            element = row.select_one('.' + field)
            info[field] = element.get_text(' ', strip=True) if element else ''
        downloads[url] = {
            **info, 'url': url, 'name': info['resolution'] or 'Download',
            'xpage': row.get('data-xpage', ''),
        }
    for item in download_links(html, page_url):
        downloads.setdefault(item['url'], item)
    return list(downloads.values())


# ──────────────────────────────────────────────
#  Series — Seasons & Episodes
# ──────────────────────────────────────────────

def get_series_detail(url: str) -> dict:
    """Scrape series page for metadata + season info."""
    url = _canonical_url(url)
    html = _page(url, "series page")

    metadata = _extract_metadata(html, url)
    post_id = _extract_series_post_id(html)
    seasons = _extract_seasons(html)

    # Parse episodes directly from the page
    episodes = _extract_episodes_from_html(html, url)

    # Current series pages include their season lists in the initial HTML.
    by_season = {}
    for episode in episodes:
        if "season" in episode:
            by_season.setdefault(episode["season"], []).append(episode)
    if by_season and all("season" in episode for episode in episodes):
        seasons = [
            {"season_number": n, "name": f"Season {n}", "episodes": by_season[n]}
            for n in sorted(by_season)
        ]

    if not seasons:
        num_seasons = metadata.get("numberOfSeasons") or 1
        seasons = [
            {"season_number": s, "name": f"Season {s}"}
            for s in range(1, int(num_seasons) + 1)
        ]

    return {
        "metadata": metadata,
        "post_id": post_id,
        "seasons": seasons,
        "episodes": episodes,
    }


def _extract_series_post_id(html: str) -> str | None:
    # This is the series id used by /ajax/Episode.  A generic data-post value
    # elsewhere on the page is only the reaction/post id and returns no data.
    m = re.search(
        r'class="[^"]*SeasonsEpisodes[^"]*"[^>]*data-id="(\d+)"', html
    )
    if m:
        return m.group(1)
    m = re.search(r'data-post="(\d+)"', html)
    return m.group(1) if m else None


def _extract_seasons(html: str) -> list[dict]:
    """Extract actual season numbers (which need not start at season 1)."""
    found = []
    seen = set()
    for m in re.finditer(
        r'class="[^"]*SeasonsEpisodes[^"]*"[^>]*data-season="season-(\d+)"',
        html,
    ):
        number = int(m.group(1))
        if number not in seen:
            seen.add(number)
            found.append({"season_number": number, "name": f"Season {number}"})
    return found


def _extract_episodes_from_html(html: str, page_url: str = BASE) -> list[dict]:
    """Parse episode links from the series page HTML."""
    episodes = []
    seen = set()
    soup = BeautifulSoup(html, "html.parser")
    for title in soup.select('a[href] episodetitle, .Seasons--Episodes a[href*="/watch/"]'):
        link = title if title.name == "a" else title.find_parent("a", href=True)
        href = _canonical_url(link["href"], page_url)
        if not href or href in seen:
            continue
        seen.add(href)
        name = title.get_text(" ", strip=True) or link.get("title", "")
        item = {"name": name, "url": href}
        numbers = re.search(r'(?:^|-)s(\d+)-?e(\d+)(?:[-/]|$)', urlsplit(href).path, re.I)
        if numbers:
            item.update(season=int(numbers[1]), episode=int(numbers[2]))
            if not item["name"]:
                item["name"] = f"Episode {item['episode']}"
        episodes.append(item)
    if episodes and all("episode" in ep for ep in episodes):
        return sorted(episodes, key=lambda ep: (ep["season"], ep["episode"]))
    return episodes[::-1]  # newest first → oldest first


def get_season_episodes(post_id: str, season: int = 1) -> list[dict]:
    """Load episodes for a given season via AJAX."""
    html = _post_form(BASE + "/ajax/Episode", {
        "season": f"season-{season}",
        "post_id": post_id,
    })
    if not html:
        raise WecimaUnavailable("Wecima episodes are unavailable")

    episodes = []
    seen = set()
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.select("a[href]"):
        href = _canonical_url(link["href"])
        if not urlsplit(href).path.startswith("/watch/") or href in seen:
            continue
        seen.add(href)
        name = link.get_text(" ", strip=True)
        episodes.append({"name": name or f"Episode {len(episodes) + 1}", "url": href})
    return episodes


# ──────────────────────────────────────────────
#  Trends
# ──────────────────────────────────────────────

def get_trends() -> list[dict]:
    url = BASE + "/trends"
    return _parse_grid_items(_page(url, "trends"), url)

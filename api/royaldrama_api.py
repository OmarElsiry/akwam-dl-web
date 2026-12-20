"""Royal-Drama scraper (Melody-template CMS).

Site structure:
  - Homepage : /home8
  - Series   : /all-series1.php
  - Movies   : /movies.php
  - Episodes : /episodes2.php
  - Watch    : /watch.php?vid=<9-char hex>
  - Search   : /search.php?keywords=...   (heavily bot-protected → best-effort)

Listing / watch pages are server-fetchable. The video player is loaded via
JavaScript, so a direct stream URL cannot be extracted server-side; the app
routes the watch URL through the generic /api/resolve-embed pipeline and also
offers the original site link as a fallback.
"""
import html as html_lib
import re
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit
from curl_cffi import requests as _req
from .provider_links import download_links
from bs4 import BeautifulSoup

BASE = "https://e.royal-drama.com"
HOMEPAGE = BASE + "/home16"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ar,en;q=0.8",
    "Referer": HOMEPAGE + "/",
}

_CAT_URLS = {
    "turkish-series":  BASE + "/category3.php?cat=turkish-series-3sk",
    "arabic-series":   BASE + "/category3.php?cat=arabic-series1-2024",
    "indian-series":   BASE + "/category3.php?cat=indian-series-2025",
    "asian-series":    BASE + "/category3.php?cat=musalsalat-asiawia",
    "foreign-series":  BASE + "/category3.php?cat=musalsalat-ajnabia-netflix",
    "anime-series":    BASE + "/category3.php?cat=musalsalat-animiee-2025",
    "tv-shows":        BASE + "/category3.php?cat=tv-shows",
    "movies":          BASE + "/category3.php?cat=aflams-2026-1",
}


def _to_google_translate_url(url: str) -> str:
    if "royal-drama.com" not in url:
        return url
    url_goog = url.replace("https://w8.royal-drama.com", "https://w8-royal--drama-com.translate.goog")
    url_goog = url_goog.replace("https://w9.royal-drama.com", "https://w9-royal--drama-com.translate.goog")
    url_goog = url_goog.replace("https://e.royal-drama.com", "https://e-royal--drama-com.translate.goog")
    url_goog = url_goog.replace("https://royal-drama.com", "https://royal--drama-com.translate.goog")
    if "?" in url_goog:
        url_goog += "&_x_tr_sl=auto&_x_tr_tl=ar"
    else:
        url_goog += "?_x_tr_sl=auto&_x_tr_tl=ar"
    return url_goog


def _fetch(url: str, timeout: int = 30) -> str | None:
    # Use the provider's canonical page first. A translated page can lose
    # data attributes and add navigation parameters to signed links.
    direct = _clean_url(url)
    for target in dict.fromkeys((direct, _to_google_translate_url(direct))):
        try:
            r = _req.get(target, headers=HEADERS, impersonate="chrome120", timeout=min(10, timeout), allow_redirects=True)
            if r.status_code in (403, 429) or 'Just a moment...' in r.text:
                if target == direct:
                    return None
                continue
            r.raise_for_status()
            return r.text.replace('-royal--drama-com.translate.goog', '.royal-drama.com').replace(
                'royal--drama-com.translate.goog', 'royal-drama.com')
        except _req.RequestsError:
            continue
    return None


def _abs(url: str) -> str:
    if not url:
        return ""
    url = html_lib.unescape(url.strip())
    if url.startswith("http"):
        return _clean_url(url)
    if url.startswith("//"):
        return _clean_url("https:" + url)
    if url.startswith("/"):
        return _clean_url(BASE + url)
    return _clean_url(BASE + "/" + url)


def _clean_url(url: str) -> str:
    """Remove Google Translate navigation wrappers and parameters from URLs."""
    url = html_lib.unescape((url or "").strip())
    if not url:
        return ""
    parts = urlsplit(url)
    if (parts.hostname or "").lower() == "translate.google.com" and parts.path == "/website":
        target = dict(parse_qsl(parts.query, keep_blank_values=True)).get("u", "")
        if target.startswith(("http://", "https://")):
            return _clean_url(target)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.removeprefix("amp;").startswith("_x_tr_")
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _normalize_server_url(url: str) -> str:
    """Normalize provider mirrors that no longer preserve embed paths."""
    url = _abs(url)
    parts = urlsplit(url)
    if (parts.hostname or "").lower() == "uqload.bz":
        # uqload.bz redirects every embed to the uqload.is homepage and drops
        # the file id; uqload.is serves the same embed path intact.
        url = urlunsplit((parts.scheme, "uqload.is", parts.path, parts.query, parts.fragment))
    return url


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def _parse_grid(html: str, force_type: str | None = None) -> list[dict]:
    """Parse the <li class="...col-..."> thumbnail cards used across listings."""
    items: list[dict] = []
    seen = set()
    for block in re.finditer(
        r'<li[^>]*class="[^"]*col-(?:xs|sm|md)-\d+[^"]*"[^>]*>(.*?)</li>',
        html, re.DOTALL,
    ):
        seg = block.group(1)
        anchor = re.search(r'<a[^>]*href="([^"]+)"[^>]*title="([^"]*)"', seg)
        if anchor:
            href, title = anchor.groups()
        else:
            anchor = re.search(r'<a[^>]*title="([^"]*)"[^>]*href="([^"]+)"', seg)
            if not anchor:
                continue
            title, href = anchor.groups()
        href = _abs(html_lib.unescape(href))
        name = _clean(title)
        if not name or "royal-drama.com" in name.lower():
            continue
        if href in seen:
            continue
        seen.add(href)

        poster_m = re.search(r'<img[^>]*src="([^"]+)"', seg)
        poster = _abs(poster_m.group(1)) if poster_m else ""
        dur_m = re.search(r'pm-label-duration">([^<]+)<', seg)
        duration = _clean(dur_m.group(1)) if dur_m else ""

        is_episode = bool(re.search(r'الحلقة|episode', name, re.IGNORECASE))
        is_series = bool(re.search(r'مسلسل|series', name, re.IGNORECASE))
        ctype = force_type or ("episode" if is_episode else "series" if is_series else "movie")

        items.append({
            "name": name,
            "url": href,
            "poster": poster,
            "duration": duration,
            "type": ctype,
            "source": "royaldrama",
        })
    return items


def search(query: str) -> list[dict]:
    """Search the provider catalog."""
    url = f"{BASE}/search.php?keywords={quote_plus(query)}"
    html = _fetch(url)
    if not html or 'Just a moment...' in html:
        raise RuntimeError('Royal Drama is unavailable')
    return _parse_grid(html)


def get_homepage() -> list[dict]:
    html = _fetch(HOMEPAGE)
    if not html or 'Just a moment...' in html:
        raise RuntimeError('Royal Drama is unavailable')
    return _parse_grid(html)


def get_series(page: int = 1) -> list[dict]:
    url = f"{BASE}/all-series1.php"
    if page > 1:
        url = f"{BASE}/all-series.php?&page={page}"
    html = _fetch(url)
    return _parse_grid(html, force_type="series") if html else []


def get_movies(page: int = 1) -> list[dict]:
    url = f"{BASE}/movies.php"
    if page > 1:
        url = f"{BASE}/movies.php?&page={page}"
    html = _fetch(url)
    return _parse_grid(html, force_type="movie") if html else []


def get_episodes_list(page: int = 1) -> list[dict]:
    url = f"{BASE}/episodes2.php"
    if page > 1:
        url = f"{BASE}/episodes.php?&page={page}"
    html = _fetch(url)
    return _parse_grid(html, force_type="episode") if html else []


def get_categories() -> list[dict]:
    return [{"slug": k, "name": k.replace("-", " ").title(), "type":
             "series" if "series" in k else "movie"} for k in _CAT_URLS]


def get_category_items(slug: str) -> list[dict]:
    url = _CAT_URLS.get(slug)
    if not url:
        return []
    html = _fetch(url)
    return _parse_grid(html) if html else []


def get_detail(url: str) -> dict:
    """Scrape a /watch.php?vid=… page for metadata + episodes + server link."""
    html = _fetch(url)
    if not html:
        return {"metadata": {}, "type": "movie", "episodes": [], "servers": []}

    # Title
    name = ""
    h1 = re.search(r"<h1[^>]*itemprop=\"name\"[^>]*>(.*?)</h1>", html, re.DOTALL)
    if h1:
        name = _clean(h1.group(1))
    if not name:
        og = re.search(r'<meta[^>]*property="og:title"[^>]*content="([^"]+)"', html)
        if og:
            name = _clean(og.group(1))

    # Poster
    poster = ""
    og_img = re.search(r'<meta[^>]*property="og:image"[^>]*content="([^"]+)"', html)
    if og_img:
        poster = _abs(og_img.group(1))
    if not poster:
        thumb = re.search(r'<meta[^>]*itemprop="thumbnailUrl"[^>]*content="([^"]+)"', html)
        if thumb:
            poster = _abs(thumb.group(1))

    # Duration
    duration = ""
    dur = re.search(r'<meta[^>]*itemprop="duration"[^>]*content="([^"]+)"', html)
    if dur:
        duration = _clean(dur.group(1))

    # Episodes (series page lists them in #SeasonN tabcontent blocks)
    episodes: list[dict] = []
    seen = set()
    for block in re.finditer(r'<div id="Season\d+"[^>]*>(.*?)</div>\s*</div>', html, re.DOTALL):
        for a in re.finditer(r'<a[^>]*href="([^"]+)"[^>]*title="([^"]*)"', block.group(1)):
            href = _abs(a.group(1))
            if "watch.php?vid=" not in href or href in seen:
                continue
            seen.add(href)
            episodes.append({
                "name": _clean(a.group(2)) or "Episode",
                "url": href,
            })

    ctype = "series" if episodes else "movie"

    view_url = url.replace("watch.php", "view.php")
    view = _fetch(view_url) or '' if view_url != url else ''
    servers = {}
    for markup in (view, html):
        soup = BeautifulSoup(markup, 'html.parser')
        for li in soup.select('[data-embed]'):
            embed = li.get('data-embed', '').strip()
            frame = BeautifulSoup(embed, 'html.parser').find('iframe') if '<' in embed else None
            src = frame.get('src') if frame else embed
            if not src or not src.startswith(('https://', 'http://', '/')):
                continue
            target = _normalize_server_url(src)
            label = li.find('strong') or li
            servers.setdefault(target, {
                'name': label.get_text(' ', strip=True) or f'Server {len(servers) + 1}',
                'url': target,
            })
        if not servers:
            for frame in soup.select('iframe[src]'):
                target = _normalize_server_url(frame['src'])
                if target and not any(t in target for t in ('youtube.com', 'youtu.be', 'recaptcha')):
                    servers.setdefault(target, {'name': f'Server {len(servers) + 1}', 'url': target})
        if servers:
            break
    downloads = download_links(html + '\n' + view, url)
    # Royal Drama serves external download host links on downloads.php?vid=...
    dl_page_url = url.replace("watch.php", "downloads.php") if "watch.php" in url else ""
    if dl_page_url and ("downloads.php" in html or "downloads.php" in view):
        dl_html = _fetch(dl_page_url) or ''
        if dl_html:
            seen_dl = {d['url'] for d in downloads}
            dl_soup = BeautifulSoup(dl_html, 'html.parser')
            for a in dl_soup.select('a[href^="http"]'):
                href = _clean_url(a.get('href', ''))
                host = (urlsplit(href).hostname or '').lower()
                if (not href or href in seen_dl
                        or 'royal-drama' in host
                        or any(s in host for s in ('facebook.', 'twitter.', 'x.com', 'telegram.', 't.me', 'instagram.', 'youtube.', 'youtu.be', 'google.'))):
                    continue
                seen_dl.add(href)
                label = a.get_text(' ', strip=True) or host
                quality = re.search(r'\b(?:\d{3,4}p|4k)\b', label, re.I)
                downloads.append({'name': label, 'url': href, 'quality': quality[0] if quality else ''})

    return {
        "metadata": {
            "name": name,
            "poster": poster,
            "duration": duration,
            "type": ctype,
        },
        "type": ctype,
        "episodes": episodes,
        "servers": list(servers.values()),
        "downloads": downloads,
    }

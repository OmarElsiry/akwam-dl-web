"""Client for Royal Drama's public listings and live search suggestions."""
import html as html_lib
import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from curl_cffi import requests as _req

from .provider_links import log_provider_failure, download_links, web_link
from .release_quality import camera_badge

BASE = "https://w13.royal-drama.com"
HOMEPAGE = BASE + "/home16"
_LEGACY_HOSTS = {"e.royal-drama.com", "w8.royal-drama.com", "w9.royal-drama.com"}
_EMPTY_SUGGESTIONS = "Live search suggestion isn't available right now"

_CAT_SLUGS = {
    "turkish-series": "turkish-series-3sk-2026-2",
    "arabic-series": "arabic-series1-2026",
    "indian-series": "indian-series-2025",
    "asian-series": "musalsalat-asiawia",
    "foreign-series": "musalsalat-ajnabia-netflix",
    "anime-series": "musalsalat-animiee-2025",
    "tv-shows": "tv-shows",
    "movies": "aflams-2026-1",
}


def _fetch(url: str, timeout: int = 10, *, data: dict | None = None) -> str | None:
    headers = {"Accept": "text/html", "Referer": HOMEPAGE}
    try:
        if data is None:
            response = _req.get(url, headers=headers, timeout=timeout)
        else:
            headers["X-Requested-With"] = "XMLHttpRequest"
            response = _req.post(url, data=data, headers=headers, timeout=timeout)
        response.raise_for_status()
    except _req.RequestsError as exc:
        log_provider_failure('Royal Drama', error=exc)
        return None
    if response.headers.get("cf-mitigated") == "challenge" or "Just a moment..." in response.text:
        log_provider_failure('Royal Drama', response)
        return None
    return response.text


def _clean_url(url: str) -> str:
    """Unwrap saved Translate links without rewriting signed query parameters."""
    url = html_lib.unescape((url or "").strip())
    parts = urlsplit(url)
    if parts.hostname == "translate.google.com" and parts.path == "/website":
        target = dict(parse_qsl(parts.query, keep_blank_values=True)).get("u", "")
        if target.startswith(("http://", "https://")):
            return _clean_url(target)
    query = "&".join(
        part for part in parts.query.split("&")
        if not part.removeprefix("amp;").startswith("_x_tr_")
    )
    host = parts.hostname or ""
    translated = "-royal--drama-com.translate.goog"
    if host.endswith(translated):
        parts = parts._replace(netloc=host.removesuffix(translated) + ".royal-drama.com")
    if host == "royal--drama-com.translate.goog":
        parts = parts._replace(netloc="royal-drama.com")
    return urlunsplit(parts._replace(query=query))


def _abs(url: str, base: str = BASE) -> str:
    try:
        target = web_link(_clean_url(url), base)
    except ValueError:
        return ""
    parts = urlsplit(target)
    if parts.hostname in _LEGACY_HOSTS:
        return urlunsplit(parts._replace(scheme="https", netloc=urlsplit(BASE).netloc))
    return target


def _watch_url(url: str, base: str = BASE) -> str:
    target = _abs(url, base)
    parts = urlsplit(target)
    host = parts.hostname or ""
    vid = dict(parse_qsl(parts.query)).get("vid")
    if (host == "royal-drama.com" or host.endswith(".royal-drama.com")) and parts.path == "/watch.php" and vid:
        return target
    return ""


def _normalize_server_url(url: str, base: str = BASE) -> str:
    """Keep the file ID when Uqload's old domain redirects to its homepage."""
    url = _abs(url, base)
    parts = urlsplit(url)
    if parts.hostname == "uqload.bz":
        return urlunsplit(parts._replace(netloc="uqload.is"))
    return url


def _title_type(name: str) -> str:
    if re.search(r"الحلقة|\bepisode\b", name, re.IGNORECASE):
        return "episode"
    if re.search(r"مسلسل|\bseries\b", name, re.IGNORECASE):
        return "series"
    return "movie"


def _parse_grid(html: str, force_type: str | None = None, *, suggestions: bool = False) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    selector = "li[data-video-id]" if suggestions else 'li[class*="col-"]'
    items = []
    seen = set()
    for block in soup.select(selector):
        if not suggestions and camera_badge(block):
            continue
        for anchor in block.select('a[href*="watch.php"]'):
            url = _watch_url(anchor["href"])
            name = (anchor.get("title") or anchor.get_text(" ", strip=True)).strip()
            if not url or not name or url in seen:
                continue
            seen.add(url)
            image = block.find("img")
            poster = ""
            if image:
                for attr in ("data-src", "data-original", "src"):
                    poster = _abs(image.get(attr, ""))
                    if poster:
                        break
            duration = block.select_one(".pm-label-duration")
            items.append({
                "name": name,
                "url": url,
                "poster": poster,
                "duration": duration.get_text(" ", strip=True) if duration else "",
                "type": force_type or _title_type(name),
                "source": "royaldrama",
            })
            break
    return items


def search(query: str) -> list[dict]:
    """Use the suggestion endpoint advertised by the provider's search box."""
    query = query.strip()
    if not query:
        return []
    markup = _fetch(BASE + "/ajax-search.php", data={"queryString": query})
    if markup is not None:
        if markup.lstrip("\ufeff").strip() == _EMPTY_SUGGESTIONS:
            return []
        items = _parse_grid(markup, suggestions=True)
        if items:
            return items
    raise RuntimeError("Royal Drama search is unavailable")


def _listing(url: str, force_type: str | None = None) -> list[dict]:
    markup = _fetch(url)
    if markup is None:
        raise RuntimeError("Royal Drama is unavailable")
    return _parse_grid(markup, force_type)


def get_homepage() -> list[dict]:
    return _listing(HOMEPAGE)


def get_series(page: int = 1) -> list[dict]:
    suffix = f"?page={page}" if page > 1 else ""
    return _listing(BASE + "/all-series1.php" + suffix, "series")


def get_movies(page: int = 1) -> list[dict]:
    suffix = f"?page={page}" if page > 1 else ""
    return _listing(BASE + "/movies.php" + suffix, "movie")


def get_episodes_list(page: int = 1) -> list[dict]:
    suffix = f"?page={page}" if page > 1 else ""
    return _listing(BASE + "/episodes2.php" + suffix, "episode")


def get_categories() -> list[dict]:
    return [{"slug": k, "name": k.replace("-", " ").title(), "type":
             "series" if "series" in k else "movie"} for k in _CAT_SLUGS]


def get_category_items(slug: str) -> list[dict]:
    category = _CAT_SLUGS.get(slug)
    return _listing(f"{BASE}/category3.php?cat={category}") if category else []


def get_detail(url: str) -> dict:
    """Read a title's metadata, episode list, and published playback hosts."""
    url = _watch_url(url)
    markup = _fetch(url) if url else None
    if not markup:
        raise RuntimeError("Royal Drama title is unavailable")

    soup = BeautifulSoup(markup, "html.parser")
    title = soup.select_one('h1[itemprop="name"]')
    og_title = soup.select_one('meta[property="og:title"]')
    name = title.get_text(" ", strip=True) if title else (og_title.get("content", "") if og_title else "")
    if not name:
        raise RuntimeError("Royal Drama title is unavailable")
    image = soup.select_one('meta[property="og:image"][content], meta[itemprop="thumbnailUrl"][content]')
    poster = _abs(image["content"], url) if image else ""
    duration = soup.select_one('meta[itemprop="duration"][content]')

    episodes = {}
    for anchor in soup.select('.tabcontent[id^="Season"] a[href]'):
        target = _watch_url(anchor["href"], url)
        title = (anchor.get("title") or anchor.get("aria-label") or anchor.get_text(" ", strip=True)).strip()
        if target:
            episodes.setdefault(target, {"name": title or "Episode", "url": target})

    ctype = _title_type(name)
    if episodes and ctype != "episode":
        ctype = "series"

    view = ""
    if ctype != "series" or not episodes:
        view_url = urlunsplit(urlsplit(url)._replace(path="/view.php"))
        view = _fetch(view_url) or ""
    servers = {}
    view_soup = BeautifulSoup(view, "html.parser")
    for page in (view_soup, soup):
        for node in page.select("[data-embed]"):
            embed = node["data-embed"].strip()
            frame = BeautifulSoup(embed, "html.parser").find("iframe") if "<" in embed else None
            src = frame.get("src", "") if frame else embed
            if not src.startswith(("https://", "http://", "/")):
                continue
            target = _normalize_server_url(src, url)
            if target:
                label = node.find("strong") or node
                servers.setdefault(target, {
                    "name": label.get_text(" ", strip=True) or f"Server {len(servers) + 1}",
                    "url": target,
                })
        if not servers and ctype != "series":
            for frame in page.select("#Playerholder iframe[src], #player iframe[src]"):
                target = _normalize_server_url(frame["src"], url)
                if target and not any(t in target for t in ("youtube.com", "youtu.be", "recaptcha")):
                    servers.setdefault(target, {"name": f"Server {len(servers) + 1}", "url": target})
        if servers:
            break

    downloads = download_links(markup + "\n" + view, url)
    if any(page.select_one('a[href*="downloads.php?vid="]') for page in (view_soup, soup)):
        dl_url = urlunsplit(urlsplit(url)._replace(path="/downloads.php"))
        dl_markup = _fetch(dl_url)
        if dl_markup:
            seen = {item["url"] for item in downloads}
            dl_soup = BeautifulSoup(dl_markup, "html.parser")
            for anchor in dl_soup.select(".downloadlist a[href]"):
                target = _abs(anchor["href"], dl_url)
                if not target or target in seen:
                    continue
                seen.add(target)
                label = anchor.get_text(" ", strip=True) or urlsplit(target).hostname
                quality = re.search(r"\b(?:\d{3,4}p|4k)\b", label, re.IGNORECASE)
                downloads.append({"name": label, "url": target, "quality": quality[0] if quality else ""})

    return {
        "metadata": {
            "name": name,
            "poster": poster,
            "duration": duration["content"] if duration else "",
            "type": ctype,
        },
        "type": ctype,
        "episodes": list(episodes.values()),
        "servers": list(servers.values()),
        "downloads": downloads,
    }

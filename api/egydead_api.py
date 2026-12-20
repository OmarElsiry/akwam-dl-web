import html as html_lib
import os
import re
import time
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from .provider_links import log_provider_failure, card_poster, web_link

VIDEO_HOSTS = [
    'uqload', 'dood', 'streamtape', 'upstream', 'vidoza', 'voe.sx',
    'mixdrop', 'filemoon', 'ok.ru', 'dailymotion', 'vk.com', 'player',
    'embed', 'video', 'stream', 'watch', 'play', 'vid', 'media',
    'streamhub', 'vidlox', 'vidhide', 'openvid', 'sendvid', 'sbplay',
    'sbembed', 'cloudemb', 'streamlare', 'supervideo',
    'hgcloud', 'vibuxer', 'minochinos', 'playmogo', 'forafile',
    'earnvids', 'dsvplay', 'doodstream', 'morencius'
]

TRAILER_HOSTS = ('youtube.com', 'youtu.be', 'vimeo.com')

BASE = "https://tv11.egydead.live"
ANNOUNCEMENTS_URL = "https://t.me/s/egydead2"
ARCHIVE_HOSTS = {
    "egydead.com", "egydead.live", "egydead.skin", "egydead.life", "egydead.org",
    "egydead.video", "egydead.fyi", "egydead.watch", "a.egydead.watch",
    "egydead.media", "a1.egydead.media",
}
TITLE_PREFIXES = {"/episode/": "episode", "/season/": "season", "/serie/": "series",
                  "/series/": "series", "/assembly/": "collection"}
NON_TITLE_ROOTS = {
    "category", "departments", "dmca", "episod", "feed", "h2", "movies",
    "page", "search", "tag", "type", "wp-admin", "year",
}
TIMEOUT = 7


class EgyDeadUnavailable(RuntimeError):
    """The provider did not make the requested content available."""


class EgyDeadAPI:
    """Read EgyDead's public titles, watch form, and official announcements."""

    def __init__(self):
        self.search_base = BASE
        self._cache = {}
        self._watch_cache = {}
        self._fc = None

    @staticmethod
    def _provider_host(host):
        return host in ARCHIVE_HOSTS or re.fullmatch(r"tv\d*\.egydead\.live", host or "") is not None

    def _title_link(self, raw, page_url):
        url = web_link(raw, page_url)
        parts = urlsplit(url)
        segments = parts.path.strip("/").split("/")
        if not self._provider_host(parts.hostname) or not segments[0]:
            return ""
        if segments[0] in NON_TITLE_ROOTS or segments[0].startswith("wp-") or parts.query or parts.fragment:
            return ""
        if any(part in parts.path for part in ("/page/", "/feed/")):
            return ""
        type_prefix = f"/{segments[0]}/"
        if type_prefix in TITLE_PREFIXES:
            if len(segments) != 2:
                return ""
        elif len(segments) != 1:
            return ""
        return parts._replace(scheme="https", path=parts.path.rstrip("/") + "/").geturl()

    @staticmethod
    def _response_page(response):
        if not response.ok or response.headers.get("cf-mitigated") == "challenge":
            return "", ""
        markup = response.content.decode("utf-8", errors="replace")
        if re.search(r"<title>\s*Just a moment\.\.\.", markup, re.I):
            return "", ""
        return response.url, markup

    def _get_firecrawl(self):
        key = os.environ.get("FIRECRAWL_API_KEY")
        if not key:
            return None
        if self._fc is None:
            try:
                from firecrawl import Firecrawl
                self._fc = Firecrawl(api_key=key, timeout=TIMEOUT, max_retries=0)
            except (ImportError, ValueError):
                return None
        return self._fc

    def _fetch_with_firecrawl(self, url):
        client = self._get_firecrawl()
        if client is None:
            return "", ""
        try:
            document = client.scrape(url, formats=["html"], timeout=TIMEOUT * 1000, proxy="basic")
            metadata = document.metadata
            page_url = metadata.url or metadata.source_url or url
            html = document.html or ""
        except Exception:
            return "", ""
        if (metadata.status_code not in (None, 200) or not self._provider_host(urlsplit(page_url).hostname)
                or re.search(r"<title>\s*Just a moment\.\.\.", html, re.I)):
            return "", ""
        return page_url, html

    def _fetch(self, url, timeout=TIMEOUT):
        if not self._provider_host(urlsplit(url).hostname):
            return "", ""
        try:
            response = requests.get(url, timeout=timeout)
        except requests.Timeout:
            return self._fetch_with_firecrawl(url)
        except requests.RequestException:
            return "", ""

        page_url, html = self._response_page(response)
        if self._provider_host(urlsplit(page_url).hostname):
            return page_url, html
        log_provider_failure('EgyDead', response)
        if response.status_code in (502, 504) and self._provider_host(urlsplit(response.url).hostname):
            if response.headers.get("cf-mitigated") != "challenge":
                return self._fetch_with_firecrawl(response.url)
        return "", ""

    def _fetch_watch_page(self, url, data):
        if not self._provider_host(urlsplit(url).hostname):
            return "", ""
        try:
            page_url, html = self._response_page(requests.post(url, data=data, timeout=TIMEOUT))
        except requests.RequestException:
            return "", ""
        return (page_url, html) if self._provider_host(urlsplit(page_url).hostname) else ("", "")

    def search(self, query: str) -> list:
        """Search the catalogue, then check official announcements when unavailable."""
        search_url = f"{self.search_base}/?s={quote_plus(query)}"
        if search_url in self._cache:
            return self._cache[search_url]

        page_url, html = self._fetch(search_url)
        page_url = page_url or search_url
        is_search = parse_qs(urlsplit(page_url).query).get("s") == [query] or "نتائج البحث" in html
        if html and is_search:
            results = self._parse_search_results("", html, page_url)
            if results or "نتائج البحث" in html or "search-no-results" in html:
                if results:
                    self._cache[search_url] = results
                return results

        announcements = self._search_announcements(query)
        if not announcements:
            raise EgyDeadUnavailable("EgyDead search is unavailable")
        return announcements

    def _parse_search_results(self, markdown: str, html: str = "", page_url: str = BASE) -> list:
        """Parse title cards and their artwork against the fetched site address."""
        fallback_names = {
            url.rstrip("/"): title
            for url, title in re.findall(r'\]\((https?://[^\s)]+)\s+"([^"]+)"\)', markdown)
        }
        soup = BeautifulSoup(html, "html.parser")
        results = {}
        for card in soup.select(".movieItem"):
            if card.find_parent(class_="pin-posts-list"):
                continue
            title = card.select_one(".BottomTitle, h1, h2, h3")
            for link in card.select("a[href]"):
                url = self._title_link(link["href"], page_url)
                if not url or url in results:
                    continue
                name = link.get("title") or (title.get_text(" ", strip=True) if title else "")
                name = name or fallback_names.get(url.rstrip("/")) or self._slug_title(url)
                item = {"name": name.strip(), "url": url, "type": self._classify_url(url), "source": "egydead"}
                poster = card_poster(card, page_url)
                if poster:
                    item["thumbnail"] = poster
                results[url] = item
                break
        return list(results.values())

    def _search_announcements(self, query):
        try:
            page_url, html = self._response_page(requests.get(
                ANNOUNCEMENTS_URL, params={"q": query}, timeout=TIMEOUT,
            ))
        except requests.RequestException:
            return []
        if not html or urlsplit(page_url).hostname != "t.me":
            return []
        return self._parse_announcements(html)

    def _parse_announcements(self, html):
        soup = BeautifulSoup(html, "html.parser")
        results = {}
        for message in reversed(soup.select('.tgme_widget_message[data-post^="egydead2/"]')):
            text = message.select_one(".tgme_widget_message_text")
            if not text:
                continue
            photo = message.select_one(".tgme_widget_message_photo_wrap[style]") or message.select_one(
                ".tgme_widget_message_video_thumb[style], .link_preview_right_image[style]")
            poster = ""
            if photo:
                match = re.search(r"""background-image:\s*url\(['"]?([^)'"]+)""", photo["style"])
                if match:
                    poster = web_link(match.group(1), ANNOUNCEMENTS_URL)
            for emoji in text.select("tg-emoji, .emoji"):
                emoji.decompose()
            # A promotional line can precede the title. Preserve inline search
            # highlights while splitting actual line breaks in the announcement.
            for br in text.select("br"):
                br.replace_with("\n")
            lines = [line.strip() for line in text.get_text().splitlines() if line.strip()]
            heading = next((line for line in lines if re.match(
                r"^(?:مشاهدة\s+)?(?:فيلم|مسلسل|انمي|كرتون|سلسلة|جميع مواسم|كل مواسم)\s", line)), "")
            if not heading:
                heading = next((line for line in lines
                                if not re.match(r"^(?:حصري[ااً]*|جديد|عاجل|الرابط|https?://)", line)), "")
            name = self._clean_title(heading)
            for link in text.select("a[href]"):
                url = self._title_link(link["href"], ANNOUNCEMENTS_URL)
                if not url or url in results:
                    continue
                label = name or self._slug_title(url)
                before_link = link.previous_sibling
                if isinstance(before_link, str):
                    variant = re.search(r"(مترجمة?|مدبلجة?)\s*:\s*$", before_link)
                    if variant:
                        label = f"{label} ({variant[1]})"
                results[url] = {
                    "name": label,
                    "url": url,
                    "source": "egydead",
                    "type": self._classify_url(url),
                    "catalogue_only": True,
                }
                post_id = message["data-post"].split("/")[-1]
                if post_id.isascii() and post_id.isdecimal():
                    results[url]["announcement_url"] = f"https://t.me/egydead2/{post_id}"
                if poster:
                    results[url]["thumbnail"] = poster
        return list(results.values())

    def _navigation(self, url, kind):
        requested_url = self._title_link(url, self.search_base)
        cache_key = (kind, requested_url)
        if cache_key in self._cache:
            return self._cache[cache_key]
        page_url, html = self._fetch(requested_url)
        if not html or not self._title_link(page_url, requested_url):
            raise EgyDeadUnavailable("EgyDead title page is unavailable")
        soup = BeautifulSoup(html, "html.parser")
        items = {}
        for link in soup.select("a[href]"):
            href = self._title_link(link["href"], page_url)
            if not href or self._classify_url(href) != kind or href in items:
                continue
            if link.find_parent(["nav", "footer"]) or link.find_parent(class_="pin-posts-list"):
                continue
            heading = link.select_one(".BottomTitle, h1, h2, h3")
            name = link.get("title") or (heading or link).get_text(" ", strip=True) or self._slug_title(href)
            items[href] = {"name": name, "url": href}
        result = list(items.values())
        if kind == "episode":
            result.reverse()
        if result:
            self._cache[cache_key] = result
        return result

    def get_seasons(self, series_url: str) -> list:
        return self._navigation(series_url, "season")

    def get_episodes(self, season_url: str) -> list:
        return self._navigation(season_url, "episode")

    def get_watch_url(self, content_url: str) -> dict:
        """Extract playback and downloads from a title's public watch form."""
        content_url = self._title_link(content_url, self.search_base)
        cached = self._watch_cache.get(content_url)
        if cached and time.monotonic() - cached[0] < 90:
            return cached[1]

        page_url, html = self._fetch(content_url)
        if not html or not self._title_link(page_url, content_url):
            raise EgyDeadUnavailable("EgyDead title page is unavailable")
        servers, downloads, direct_urls = self._extract_from_html(html, page_url)
        if not servers and not direct_urls:
            soup = BeautifulSoup(html, "html.parser")
            form = soup.select_one('.watchNow form[method="post" i]')
            if form:
                action = web_link(form.get("action") or page_url, page_url)
                data = {field["name"]: field.get("value", "") for field in form.select('input[type="hidden"][name]')}
                data.setdefault("View", "1")
                watch_url, watch_html = self._fetch_watch_page(action, data)
                if watch_html:
                    page_url = watch_url
                    servers, watch_downloads, direct_urls = self._extract_from_html(watch_html, page_url)
                    downloads = watch_downloads or downloads
                elif not downloads:
                    raise EgyDeadUnavailable("EgyDead watch servers are unavailable")

        result = {
            "servers": servers,
            "downloads": downloads,
            "direct_urls": direct_urls[:3],
            "page_url": page_url,
        }
        if servers or downloads or direct_urls:
            if len(self._watch_cache) >= 128:
                self._watch_cache.pop(next(iter(self._watch_cache)), None)
            self._watch_cache[content_url] = (time.monotonic(), result)
        return result

    @staticmethod
    def _slug_title(url):
        return unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]).replace("-", " ").strip()

    @staticmethod
    def _normalize_media_url(raw_url: str, page_url: str = '') -> str:
        """Decode an extracted URL and make site-relative links absolute."""
        url = html_lib.unescape((raw_url or '').strip())
        if url.startswith('//'):
            return f'https:{url}'
        if page_url:
            return urljoin(page_url, url)
        return url

    def _extract_from_html(self, html: str, page_url: str = ''):
        """Extract servers, downloads, and direct URLs from HTML content."""
        servers = []
        downloads = []
        direct_urls = []

        if not html:
            return servers, downloads, direct_urls

        soup = BeautifulSoup(html, 'html.parser')
        seen = set()
        for row in soup.select('li[data-link]'):
            url = web_link(row.get('data-link'), page_url)
            if not url or url in seen:
                continue
            seen.add(url)
            label = (row.find('p') or row).get_text(' ', strip=True)
            servers.append({'name': label or f'Server {len(servers) + 1}', 'url': url})

        seen.clear()
        for row in soup.select('.donwload-servers-list li, .download-servers-list li'):
            anchor = row.find('a', href=True)
            url = web_link(anchor['href'], page_url) if anchor else ''
            if not url or url in seen:
                continue
            seen.add(url)
            label = row.select_one('.ser-name')
            quality = row.select_one('.server-info em, .quality')
            downloads.append({
                'name': label.get_text(' ', strip=True) if label else 'Direct Download',
                'quality': quality.get_text(' ', strip=True) if quality else '',
                'url': url,
            })

        # 3. Fallback: Parse iframes
        if not servers:
            all_iframes = re.findall(r'<iframe[^>]+src=["\']([^"\']+)["\']', html, re.IGNORECASE)
            embed_urls = [
                src for src in all_iframes
                if any(h in src.lower() for h in VIDEO_HOSTS)
                and not any(h in src.lower() for h in TRAILER_HOSTS)
                and 'recaptcha' not in src
                and 'facebook.com/plugins' not in src
            ]
            for i, url in enumerate(embed_urls[:5]):
                servers.append({
                    'name': f'Server {i+1}',
                    'url': self._normalize_media_url(url, page_url),
                })

        # 4. Sanitized iframe divs
        if not servers:
            sanitized = re.findall(
                r'<div[^>]+src=["\']([^"\']+)["\'][^>]+data-original-tag=["\']iframe["\']',
                html, re.IGNORECASE
            )
            if not sanitized:
                sanitized = re.findall(
                    r'<div[^>]+data-original-tag=["\']iframe["\'][^>]+src=["\']([^"\']+)["\']',
                    html, re.IGNORECASE
                )
            embed_urls = [
                src for src in sanitized
                if any(h in src.lower() for h in VIDEO_HOSTS)
                and not any(h in src.lower() for h in TRAILER_HOSTS)
                and 'recaptcha' not in src
            ]
            for i, url in enumerate(embed_urls[:5]):
                servers.append({
                    'name': f'Server {i+1}',
                    'url': self._normalize_media_url(url, page_url),
                })

        # A download mirror can end in .mp4 and still serve an HTML page.
        # Only player sources and script media references are stream candidates.
        candidates = [elem['src'] for elem in soup.select('video[src], source[src]')]
        for script in soup.find_all('script'):
            candidates.extend(re.findall(
                r"""https?://[^\s"'<>]+?\.(?:mp4|m3u8|mkv|webm)(?:[?#][^\s"'<>]*)?(?=[\s"'<>]|$)""",
                script.get_text(), re.IGNORECASE))
        for raw in candidates:
            url = web_link(raw, page_url)
            if url and url not in direct_urls:
                direct_urls.append(url)

        # 6. data-src fallback
        if not servers and not direct_urls:
            ds = [element["data-src"] for element in soup.select(
                'iframe[data-src], [data-original-tag="iframe"][data-src]'
            )]
            embed_urls = [
                u for u in ds
                if any(h in u.lower() for h in VIDEO_HOSTS)
                and not any(h in u.lower() for h in TRAILER_HOSTS)
            ]
            for i, url in enumerate(embed_urls[:5]):
                servers.append({
                    'name': f'Server {i+1}',
                    'url': self._normalize_media_url(url, page_url),
                })

        return servers, downloads, direct_urls

    # ------------------------------------------------------------------ #
    #  Utilities
    # ------------------------------------------------------------------ #

    @staticmethod
    def _classify_url(url: str) -> str:
        path = urlsplit(url).path
        return next((kind for prefix, kind in TITLE_PREFIXES.items() if path.startswith(prefix)), "movie")

    @staticmethod
    def _clean_title(title: str) -> str:
        title = title.strip()
        title = re.sub(
            r'^(مشاهدة\s+)?(فيلم(?:\s+الانيميشن)?|مسلسل|انمي|كرتون|سلسلة|جميع مواسم|كل مواسم)\s+',
            '', title
        )
        title = re.sub(
            r'\s+(مترجم|مدبلج|كامل|مترجمة)(\s+.*)?$',
            '', title
        )
        return title.strip()

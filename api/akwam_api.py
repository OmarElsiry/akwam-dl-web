import html as html_lib
import re
import warnings

from bs4 import BeautifulSoup
from .provider_links import card_poster, web_link
from urllib.parse import urljoin, urlparse, quote_plus, unquote

from requests import get
from requests.exceptions import SSLError
from urllib3.exceptions import InsecureRequestWarning

HTTP = 'https://'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def safe_get(url, **kwargs):
    kwargs.setdefault('headers', HEADERS)
    kwargs.setdefault('timeout', 30)
    return get(url, **kwargs)


_AKWAM_CDN_DOMAINS = ('downet.net', 'dl365s.com')


def _is_downet_url(url):
    """Return True only for Akwam's known media CDNs, never lookalike hosts."""
    hostname = (urlparse(url).hostname or '').lower().rstrip('.')
    return any(hostname == d or hostname.endswith('.' + d) for d in _AKWAM_CDN_DOMAINS)


def _extract_media_url(page_html, page_url):
    """Extract an MP4/MKV URL from an Akwam watch or download page."""
    media_url = r'([^"\']+\.(?:mp4|mkv)(?:\?[^"\']*)?)'
    patterns = (
        rf'<source\b[^>]*\bsrc=["\']{media_url}["\']',
        rf'<a\b[^>]*\bhref=["\']{media_url}["\'][^>]*\bdownload\b',
        rf'<a\b[^>]*\bhref=["\']{media_url}["\']',
    )
    for pattern in patterns:
        match = re.search(pattern, page_html, re.IGNORECASE)
        if match:
            return urljoin(page_url, html_lib.unescape(match.group(1)))
    return None


def _get_downet_media(session, media_url, **kwargs):
    """Fetch media with a host-scoped fallback for Akwam CDN broken TLS chains."""
    try:
        return session.get(media_url, **kwargs)
    except SSLError:
        if not _is_downet_url(media_url):
            raise

        # Akwam CDN shards (downet.net / dl365s.com) currently send an incomplete
        # certificate chain. Keep verification enabled everywhere else and retry
        # only these exact provider hosts so Akwam playback can use byte ranges.
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', InsecureRequestWarning)
            return session.get(media_url, verify=False, **kwargs)

class AkwamAPI:
    def __init__(self, base_url="https://akwam.ss/"):
        self.base_url = base_url.rstrip('/')

    @staticmethod
    def _links(response, section):
        response.raise_for_status()
        if b'Just a moment...' in response.content or b'page-akwam' in response.content:
            raise RuntimeError('Akwam returned a landing page')
        results = {}
        soup = BeautifulSoup(response.content.decode(errors='replace'), 'html.parser')
        for link in soup.select('a[href]'):
            url = web_link(link['href'], response.url).split('#')[0]
            parsed = urlparse(url)
            if parsed.hostname != urlparse(response.url).hostname or parsed.scheme not in ('http', 'https'):
                continue
            if not re.match(rf'^/{re.escape(section)}/[0-9]+(?:/|$)', parsed.path):
                continue
            if url in results:
                continue
            card = link.find_parent(class_='entry-box') or link
            if section == 'episode':
                card = link.find_parent(class_='bg-primary2') or card
            title = card.select_one('h2, .entry-title' if section == 'episode' else '.entry-title')
            image = card.find('img')
            name = title.get_text(' ', strip=True) if title else ''
            if not name and image:
                name = image.get('alt', '').strip()
            if not name:
                name = unquote(parsed.path.rstrip('/').split('/')[-1]).replace('-', ' ').title()
            item = {'name': name, 'url': url}
            if section == 'episode':
                label = image.get('alt', '') if image else ''
                match = re.search(r'(?:الحلقة|حلقة|Episode)\s*(\d+)', name, re.I)
                match = match or re.match(r'\s*(\d+)\s*:', label)
                if match:
                    item['episode'] = int(match[1])
                    subtitle = re.sub(r'^\s*\d+\s*:\s*', '', label).strip()
                    if subtitle:
                        item['name'] = subtitle
            poster = card_poster(card, response.url)
            if poster:
                item['poster'] = poster
            year = card.select_one('.badge-secondary')
            if year and re.fullmatch(r'(19|20)\d{2}', year.get_text(strip=True)):
                item['year'] = year.get_text(strip=True)
            results[url] = item
        return list(results.values())

    def search(self, query, type='movie', page=1):
        if type not in ('movie', 'series'):
            raise ValueError('Unknown content type')
        url = f'{self.base_url}/search?q={quote_plus(query)}&section={type}&page={page}'
        results = self._links(safe_get(url, timeout=12), type)
        # Some searches match individual words, pushing complete matches off page one.
        words = re.findall(r'\w+', query.casefold())
        if len(words) > 1 and page == 1 and len(results) >= 20:
            def relevant(items):
                return [item for item in items if all(w in item['name'].casefold() for w in words)]
            matches = relevant(results)
            if not matches:
                try:
                    return relevant(self.search(max(words, key=len), type))
                except Exception:
                    return results  # Keep the original page if the extra request failed.
            return matches
        return results

    def get_episodes(self, series_url):
        episodes = self._links(safe_get(series_url), 'episode')
        if all('episode' in item for item in episodes):
            return sorted(episodes, key=lambda item: item['episode'])
        return episodes[::-1]

    def get_qualities(self, content_url):
        """Parse quality tabs from an Akwam movie/series page.

        New site structure:
          - Tab labels: <li><a href="#tab-4" class="selected">720p</a></li>
          - Watch link: <a href="https://akwam.it/watch/{id}/{movie_id}/{slug}">مشاهدة</a>
          - Download link: <a href="https://akwam.it/download/{id}/{movie_id}/{slug}">تحميل</a>
          - Size: <span class="font-size-14 mr-auto">863.1 MB</span>
        """
        response = safe_get(content_url, timeout=12)
        html = response.content.decode('utf-8', errors='replace')

        response.raise_for_status()
        page_url = response.url if isinstance(response.url, str) else content_url
        soup = BeautifulSoup(html, 'html.parser')
        choices = {}
        for tab in soup.select('a[href^="#tab-"]'):
            block = soup.find(id=tab['href'][1:])
            if not block:
                continue
            watch = download = size = ''
            for a in block.select('a[href]'):
                url = web_link(a['href'], page_url)
                if not url:
                    continue
                path = urlparse(url).path
                if path.startswith('/watch/'):
                    watch = url
                elif path.startswith(('/download/', '/link/')):
                    download = url
                    label = a.select_one('.mr-auto')
                    size = label.get_text(' ', strip=True) if label else ''
            target = download or watch
            if target:
                choices[target] = {
                    'quality': tab.get_text(' ', strip=True) or 'Original',
                    'link_id': target, 'watch_url': watch,
                    'download_url': download, 'size': size,
                }
        if not choices:
            for anchor in soup.select('a[href]'):
                url = web_link(anchor['href'], page_url)
                if not re.match(r'^/(?:link|download)/[0-9]+', urlparse(url).path):
                    continue
                label = anchor.get('data-quality') or anchor.get_text(' ', strip=True)
                choices[url] = {
                    'quality': label or 'Original', 'link_id': url, 'watch_url': '',
                    'download_url': url, 'size': '',
                }
        return list(choices.values())

    def get_download_links(self, content_url_or_link_id):
        """Return all download URLs from the quality tabs."""
        if content_url_or_link_id.startswith('http'):
            qualities = self.get_qualities(content_url_or_link_id)
            return [q['download_url'] for q in qualities if q['download_url']]
        return []

    def resolve_direct_url(self, target_url):
        """Extract the direct .mp4 URL from a watch or download page.

        Watch page: <source src="https://s{id}.downet.net/.../{slug}.mp4" ...>
        Download page: <a href="https://s{id}.downet.net/.../{slug}.mp4" download ...>
        """
        if not target_url:
            return None
        if not target_url.startswith('http'):
            target_url = HTTP + target_url

        try:
            r = safe_get(target_url, timeout=12)
            r.raise_for_status()
            html = r.content.decode('utf-8', errors='replace')

            return _extract_media_url(html, r.url)
        except Exception:
            return None

    def get_fresh_stream_url(self, target_url):
        """Fetch direct mp4 URL preserving cookies for CDN access."""
        import requests as _req
        if not target_url.startswith('http'):
            target_url = HTTP + target_url

        session = _req.Session()
        session.headers.update(HEADERS)
        try:
            r = session.get(target_url, timeout=30)
            html = r.content.decode('utf-8', errors='replace')

            media_url = _extract_media_url(html, r.url)
            if media_url and _is_downet_url(media_url):
                return session, media_url, r.url

            return None, None, None
        except Exception:
            return None, None, None

    def stream_video(self, target_url, range_header=None):
        """Resolve and stream from a watch/download page."""
        session, mp4_url, page_url = self.get_fresh_stream_url(target_url)
        if not mp4_url:
            return None, None

        headers = {
            'Referer': page_url or target_url,
            'Accept': '*/*',
            'Accept-Encoding': 'identity',
        }
        if range_header:
            headers['Range'] = range_header

        try:
            # Some shards intermittently return an error for a valid range.
            # Retry the same GET once, only before handing any bytes to the client.
            for attempt in range(2):
                resp = _get_downet_media(
                    session, mp4_url, headers=headers, stream=True, timeout=(15, 300)
                )
                if (attempt or resp.status_code not in (500, 502, 503, 504)
                        or 'retry-after' in resp.headers or 'cf-mitigated' in resp.headers):
                    break
                resp.close()
            content_type = resp.headers.get('content-type', '').split(';', 1)[0].lower()
            if not content_type or content_type == 'application/octet-stream':
                media_path = urlparse(mp4_url).path.lower()
                if media_path.endswith('.mp4'):
                    content_type = 'video/mp4'
                elif media_path.endswith('.mkv'):
                    content_type = 'video/x-matroska'
                else:
                    content_type = 'application/octet-stream'
            info = {
                'status_code': resp.status_code,
                'content_type': content_type,
                'content_length': resp.headers.get('content-length'),
                'content_range': resp.headers.get('content-range'),
                'accept_ranges': resp.headers.get('accept-ranges', 'bytes'),
            }
            return resp, info
        except Exception:
            return None, None

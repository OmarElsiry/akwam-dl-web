import html as html_lib
import re
import warnings
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic

from bs4 import BeautifulSoup
from .provider_links import card_poster, web_link
from .release_quality import camera_badge
from urllib.parse import urljoin, urlparse, quote_plus, unquote

from requests import Session, get
from requests.exceptions import RequestException, SSLError, Timeout
from urllib3.exceptions import InsecureRequestWarning

HTTP = 'https://'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def safe_get(url, **kwargs):
    kwargs.setdefault('headers', HEADERS)
    kwargs.setdefault('timeout', 30)
    return get(url, **kwargs)


PAGE_HOSTS = {'ak.sv', 'akwam.it', 'akwam.to', 'akwam.ss'}
_AKWAM_CDN_DOMAINS = ('downet.net', 'dl365s.com')
_MAX_PLAYER_PAGE = 1024 * 1024


def _is_downet_url(url):
    """Return True only for Akwam's known media CDNs, never lookalike hosts."""
    parts = urlparse(url)
    if parts.scheme not in ('http', 'https') or parts.username or parts.password:
        return False
    hostname = (parts.hostname or '').lower().rstrip('.')
    return any(hostname == d or hostname.endswith('.' + d) for d in _AKWAM_CDN_DOMAINS)


def _extract_media_url(page_html, page_url, quality=None):
    """Extract an MP4/MKV URL from an Akwam watch or download page."""
    if quality and '/watch/' in urlparse(page_url).path:
        # A watch tab can include every rendition with the largest first.
        sources = BeautifulSoup(page_html, 'html.parser').select('video source[src], video[src]')
        for source in sources:
            label = source.get('size') or source.get('res') or source.get('label') or ''
            match = re.search(r'(?<!\d)(\d{3,4})p?\b', label, re.I)
            if not match:
                match = re.search(r'(?<!\d)(\d{3,4})p\b', unquote(urlparse(source['src']).path), re.I)
            if match and match[1] == quality.rstrip('p'):
                return web_link(source['src'], page_url)
        if sources:
            return None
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


def _retryable(response):
    return (response.status_code in (500, 502, 503, 504)
            and 'retry-after' not in response.headers and 'cf-mitigated' not in response.headers)


def _media_request(session, url, headers, timeout):
    for attempt in range(2):
        try:
            response = _get_downet_media(session, url, headers=headers, stream=True, timeout=timeout)
        except RequestException:
            if attempt:
                raise
            continue
        if attempt or not _retryable(response):
            return response
        response.close()


# MP4 sample tables at the front of a film can exceed 6 MB. Read ahead a
# bounded number of contiguous blocks while sending the first block immediately.
# Pool and memory bounds apply independently of the duration of the movie.
_READERS = ThreadPoolExecutor(max_workers=12, thread_name_prefix='akwam-range')
# Four equal 1 MiB blocks per round keep the first seek responsive and
# avoid a partial last block on the player's 8 MiB requests.
_BLOCK = 1024 * 1024


class _PlaybackWindow:
    def __init__(self, first, session, media, headers, start, end, total):
        self.first, self.session, self.media = first, session, media
        self.headers = headers.copy()
        self.start, self.end, self.total = start, end, total
        self.cancelled = Event()
        self.pending = deque()
        etag = first.headers.get('etag', '')
        if etag and not etag.startswith('W/'):
            self.headers['If-Range'] = etag

    def _read(self, start, end):
        if self.cancelled.is_set():
            return b''
        headers = self.headers.copy()
        with Session() as session:
            session.headers.update(self.session.headers)
            session.cookies.update(self.session.cookies)
            data = bytearray()
            for attempt in range(2):
                if self.cancelled.is_set():
                    return b''
                offset = start + len(data)
                headers['Range'] = f'bytes={offset}-{end}'
                try:
                    with _media_request(session, self.media, headers, (6, 18)) as response:
                        if (response.status_code != 206 or
                                response.headers.get('content-range') != f'bytes {offset}-{end}/{self.total}' or
                                response.headers.get('content-type', '').startswith(('text/', 'application/json'))):
                            raise IOError('Invalid Akwam playback range')
                        for block in response.iter_content(chunk_size=65536):
                            if self.cancelled.is_set():
                                return b''
                            if len(data) + len(block) > end - start + 1:
                                raise IOError('Akwam sent more than the requested range')
                            data.extend(block)
                except RequestException:
                    if attempt:
                        raise
                if len(data) == end - start + 1:
                    return data
            raise IOError('Incomplete Akwam playback range')

    def iter_content(self, chunk_size):
        def schedule():
            nonlocal offset
            if offset <= self.end and not self.cancelled.is_set():
                last = min(self.end, offset + _BLOCK - 1)
                self.pending.append(_READERS.submit(self._read, offset, last))
                offset = last + 1

        offset = self.start + _BLOCK
        try:
            for _ in range(3):
                schedule()
            received = 0
            try:
                for data in self.first.iter_content(chunk_size=chunk_size):
                    received += len(data)
                    if received > _BLOCK:
                        raise IOError('Akwam sent more than the requested range')
                    yield data
            except RequestException:
                pass  # Resume at the first unread byte, preserving the original range.
            if received < _BLOCK:
                rest = self._read(self.start + received, self.start + _BLOCK - 1)
                yield bytes(rest)
            # Replace the completed first read immediately, even when the
            # next block in playback order is the slowest one.
            schedule()
            while self.pending:
                block = self.pending.popleft().result()
                schedule()
                for pos in range(0, len(block), chunk_size):
                    yield bytes(block[pos:pos + chunk_size])
        finally:
            self.close()

    def close(self):
        if self.cancelled.is_set():
            return
        self.cancelled.set()
        for future in self.pending:
            future.cancel()
        self.first.close()
        self.session.close()


class AkwamAPI:
    def __init__(self, base_url="https://akwam.ss/"):
        self.base_url = base_url.rstrip('/')

    @staticmethod
    def _links(response, section, *, listing=False):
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
            if listing and camera_badge(card):
                continue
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
            if listing:
                item['type'] = section
                item['genres'] = [g.get_text(strip=True) for g in card.select('.badge-light')[:2]]
            results[url] = item
        return list(results.values())

    def browse(self, section):
        path = {'movies': 'movies', 'series': 'series', 'arabic': 'movies?section=29'}[section]
        try:
            response = safe_get(f'{self.base_url}/{path}', timeout=(3, 14 if section == 'arabic' else 10))
        except Timeout:
            if section != 'arabic':
                raise
            # The category filter is slow at peak times. The front page also
            # lists recent Arabic releases, mixed in with foreign films.
            response = safe_get(f'{self.base_url}/one', timeout=(2, 4))
        return self._links(response, 'series' if section == 'series' else 'movie', listing=True)

    def search(self, query, type='movie', page=1):
        if type not in ('movie', 'series'):
            raise ValueError('Unknown content type')

        deadline = monotonic() + 12

        def listing(term, number):
            url = f'{self.base_url}/search?q={quote_plus(term)}&section={type}&page={number}'
            timeout = 12 if term == query else max(.1, min(4, deadline - monotonic()))
            return self._links(safe_get(url, timeout=timeout), type)

        results = listing(query, page)
        words = re.findall(r'\w+', query.casefold())
        if page != 1 or not words:
            return results

        def exact_first(items):
            return sorted(items, key=lambda item: item['name'].casefold() != query.casefold())

        if len(words) == 1:
            return exact_first(results)

        def relevant(items):
            matches = []
            for item in items:
                text = item['name'].casefold() + ' ' + str(item.get('year') or '')
                if all(word in text for word in words):
                    matches.append(item)
            return exact_first(matches)

        matches = relevant(results)
        if matches:
            return matches
        if 0 < len(results) < 20:
            return results
        # Akwam can match any word. Even the most specific word may have
        # multiple pages of newer releases ahead of the requested movie.
        term = max(words, key=len)
        previous = None
        for number in range(1, 5):
            if monotonic() >= deadline:
                break
            try:
                items = listing(term, number)
            except (RequestException, RuntimeError):
                return results if number == 1 else []
            matches = relevant(items)
            if matches or len(items) < 20 or items == previous:
                return matches
            previous = items
        return []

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
                elif (path.startswith(('/download/', '/link/')) and
                      'link-torrent' not in a.get('class', []) and
                      (not download or 'link-download' in a.get('class', []))):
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
                if 'link-torrent' in anchor.get('class', []):
                    continue
                url = web_link(anchor['href'], page_url)
                if not re.match(r'^/(?:link|download)/[0-9]+', urlparse(url).path):
                    continue
                published = anchor.get('data-quality', '').strip()
                resolution = re.search(r'(?<!\d)(\d{3,4}\s*p|4K)\b', anchor.get_text(' ', strip=True), re.I)
                label = published or (resolution[1] if resolution else 'Original')
                size = anchor.select_one('.mr-auto')
                choices[url] = {
                    'quality': label, 'link_id': url, 'watch_url': '',
                    'download_url': url, 'size': size.get_text(' ', strip=True) if size else '',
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

    def get_fresh_stream_url(self, target_url, quality=None, *, timeout=12):
        """Read bounded player markup and stop before following a file redirect."""
        if not target_url.startswith('http'):
            target_url = HTTP + target_url

        session = Session()
        session.headers.update(HEADERS)
        try:
            deadline = monotonic() + timeout
            for _ in range(3):
                remaining = deadline - monotonic()
                if remaining <= 0 or urlparse(target_url).netloc not in PAGE_HOSTS:
                    break
                with session.get(target_url, timeout=remaining, stream=True, allow_redirects=False) as r:
                    if r.is_redirect:
                        target_url = web_link(r.headers['Location'], r.url)
                        if _is_downet_url(target_url):
                            return session, target_url, r.url
                        continue
                    r.raise_for_status()
                    if r.headers.get('content-type', '').lower().startswith(('video/', 'application/octet-stream')):
                        break
                    body = bytearray()
                    for chunk in r.iter_content(32768):
                        if len(body) + len(chunk) > _MAX_PLAYER_PAGE or monotonic() > deadline:
                            raise ValueError('Akwam player page exceeded its limit')
                        body.extend(chunk)
                    media = _extract_media_url(body.decode('utf-8', errors='replace'), r.url, quality)
                    if media and _is_downet_url(media):
                        return session, media, r.url
                    break
        except (RequestException, ValueError):
            pass
        session.close()
        return None, None, None

    def stream_video(self, target_url, range_header=None, quality=None, watch=None, playback=False):
        """Retry a failed edition using the publisher's matching watch source."""
        response, info = self._stream_page(target_url, range_header, quality, playback)
        if (watch and quality and watch != target_url and
                (response is None or (info['status_code'] >= 500 and _retryable(response)))):
            if response is not None:
                response.close()
            return self._stream_page(watch, range_header, quality, playback)
        return response, info

    def _stream_page(self, target_url, range_header, quality, playback):
        session, mp4_url, page_url = self.get_fresh_stream_url(target_url, quality)
        if not mp4_url:
            return None, None

        headers = {
            'Referer': page_url or target_url,
            'Accept': '*/*',
            'Accept-Encoding': 'identity',
        }
        window = re.fullmatch(r'bytes=(\d{1,19})-(\d{1,19})', range_header or '') if playback else None
        if window:
            start, end = map(int, window.groups())
            if end - start + 1 > _BLOCK:
                range_header = f'bytes={start}-{start + _BLOCK - 1}'
            else:
                window = None
        if range_header:
            headers['Range'] = range_header

        try:
            resp = _media_request(session, mp4_url, headers, (6, 18) if playback else (15, 300))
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
            etag = resp.headers.get('etag', '')
            if re.fullmatch(r'"[!-~]{1,128}"', etag):
                info['etag'] = etag
            if window and resp.status_code == 206:
                reported = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', info['content_range'] or '')
                if reported:
                    actual, last, total = map(int, reported.groups())
                    end = min(end, total - 1)
                    if (actual == start and last == start + _BLOCK - 1 and last < end and
                            content_type.startswith('video/') and
                            info['content_length'] in (None, str(_BLOCK))):
                        info.update(content_length=str(end - start + 1), content_range=f'bytes {start}-{end}/{total}')
                        return _PlaybackWindow(resp, session, mp4_url, headers, start, end, total), info
            return resp, info
        except Exception:
            session.close()
            return None, None

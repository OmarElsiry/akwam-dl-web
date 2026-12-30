"""Shahid4u's public filtering form, season tabs and published player links."""
import re
from functools import lru_cache
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, quote, quote_plus, unquote, urlsplit

import httpx
from bs4 import BeautifulSoup

from .provider_links import EPISODE_SUFFIX, SEASON_NAMES, SEASON_SUFFIX, TITLE_PREFIX, card_poster, web_link
from .public_catalogue import CatalogueUnavailable, on_site, page, player_url
from .release_quality import camera_badge

BASE = 'https://shahid4u.fans'
ORIGINS = {BASE}
PLAYER = 'mycima-my.com'
VIDEO_HOST = 'ednlink.cddn.space'
EPISODE = re.compile(r'(?:الحلق[ةه]|حلق[ةه]|Episode)\s*(\d+)', re.I)
SEASON_EPISODE = re.compile(r'\s+الموسم\s+(.{1,24}?)\s+(?:الحلق[ةه]|حلق[ةه])\s*(\d+)\b')
SEASON_PAGE = BASE + '/wp-content/themes/shahid4u/Ajaxt/Single/Episodes.php'
PAGE_TIMEOUT = 23


def owns(url):
    return on_site(url, ORIGINS)


def _fetch_page(url):
    start = monotonic()
    try:
        return page(url, ORIGINS, timeout=PAGE_TIMEOUT)
    except CatalogueUnavailable as exc:
        # Retry short network interruptions only. Do not retry verification,
        # HTTP errors or a publisher that has already used the request budget.
        if not isinstance(exc.__cause__, httpx.TransportError) or monotonic() - start > 4:
            raise
        return page(url, ORIGINS, timeout=PAGE_TIMEOUT - 4)


class _Listing:
    """Share in-flight reads, without caching errors or blocking unrelated titles."""
    def __init__(self):
        self.lock = Lock()
        self.expires = 0
        self.soup = None

    def read(self, url):
        with self.lock:
            if self.soup is None or monotonic() >= self.expires:
                self.soup = _fetch_page(url)
                # Start the lifetime after the slow response, not at the start
                # of a global clock interval. Never store visitor cookies.
                self.expires = monotonic() + (300 if '/filtering/' in url else 120)
            return self.soup


@lru_cache(maxsize=24)
def _public_page(url):
    return _Listing()


def _read(url):
    return _public_page(url).read(url)


def _title(raw):
    link = web_link(raw, BASE)
    parts = urlsplit(link)
    path = unquote(parts.path)
    if (not owns(link) or parts.query or parts.fragment or len(link) > 2048 or
            not re.fullmatch(r'/(?:series/|مشاهدة-|فيلم-|مسلسل-)[\w-][\w.-]*/?', path)):
        return ''
    return link


def _clean(name):
    words = ' '.join(name.split())
    words = re.sub(r'(?:\s*[-–|]?\s*شاهد فور يو)$', '', words)
    return re.sub(r'^(?:مشاهدة\s+)?(?:فيلم|مسلسل|انمي|أنمي)\s+', '', words).strip()


def _name(soup):
    tag = soup.select_one('meta[property="og:title"]')
    heading = soup.select_one('h1, title')
    raw = tag.get('content') if tag else ''
    return _clean(raw or (heading.get_text(' ', strip=True) if heading else ''))


def _poster(link):
    image = link.select_one('[data-lazy-style]')
    if image:
        match = re.search(r'url\(\s*["\']?([^)"\']+)', image['data-lazy-style'])
        if match:
            return web_link(match[1], BASE)
    return card_poster(link, BASE)


def _number(text):
    return int(text) if text.isdecimal() else SEASON_NAMES.get(text)


def _series_name(title):
    # Any episode is a valid entry point into the complete season picker.
    return re.split(r'\s+(?:الموسم|الحلق[هة]|حلقة|Episode)\s*', title, maxsplit=1, flags=re.I)[0]


def _grid(grid):
    for link in grid.select('.Thumb--GridItem a[href]'):
        url = _title(link['href'])
        name = _clean(link.get('title') or link.get_text(' ', strip=True))
        if url and name:
            yield link, url, name


def browse(section):
    slug = {'movies': 'افلام-اجنبي', 'series': 'مسلسلات-اجنبي', 'arabic': 'افلام-عربي'}[section]
    soup = _fetch_page(f'{BASE}/category/{quote(slug).lower()}/')
    items = {}
    for link, url, name in _grid(soup):
        if camera_badge(link.find_parent(class_='Thumb--GridItem') or link):
            continue
        series = bool(EPISODE.search(name) or '/series/' in url)
        if series != (section == 'series'):
            continue
        if series:
            name = _series_name(name)
        # Fresh episode listings often contain a whole season of one show.
        key = name.casefold() if series else url
        if key in items:
            continue
        year = link.select_one('.year')
        items[key] = {'url': url, 'name': name, 'type': 'series' if series else 'movie',
                      'source': 'sahid4u', 'poster': _poster(link),
                      'year': year.get_text(strip=True).strip('() ') if year else ''}
    return list(items.values())


def _from_link(url):
    url = url.split('#', 1)[0].split('?', 1)[0]
    if not _title(url):
        return []
    soup = _read(url)
    name = _name(soup)
    if not name:
        return []
    kind = 'series' if '/series/' in url else 'episode' if EPISODE.search(name) else 'movie'
    image = soup.select_one('meta[property="og:image"]')
    return [{'url': url, 'name': name, 'type': kind, 'source': 'sahid4u',
             'poster': web_link(image['content'], BASE) if image and image.get('content') else ''}]


def search(query):
    if query.startswith(('https://', 'http://')):
        return _from_link(query)
    term = TITLE_PREFIX.sub('', query.strip())
    season = SEASON_SUFFIX.search(term)
    suffix = season or EPISODE_SUFFIX.search(term)
    episode = suffix[2 if season else 1] if suffix else None
    if suffix:
        term = term[:suffix.start()].strip()
    if not term:
        return []
    soup = _read(f'{BASE}/filtering/?keywords={quote_plus(term)}')
    grid = soup.select_one('#MainFiltar')
    if grid is None:
        raise CatalogueUnavailable('Invalid Shahid4u results')
    items = {}
    exact = {}
    for link, url, name in _grid(grid):
        match = EPISODE.search(name)
        if match or '/series/' in url:
            numbers = SEASON_EPISODE.search(name) if episode and season else None
            kind, name = 'series', _series_name(name)
            if (numbers and name.casefold() == term.casefold() and _number(numbers[1]) == _number(season[1])
                    and int(numbers[2]) == int(episode) and '/series/' not in url):
                exact[url] = {'url': url, 'name': f'{name} · S{_number(season[1])} E{int(episode)}',
                              'type': 'episode', 'episode': int(episode), 'source': 'sahid4u', 'poster': _poster(link)}
            key = (kind, name.casefold())
        elif suffix:
            continue
        else:
            kind, key = 'movie', url
        if key not in items:
            items[key] = {'url': url, 'name': name, 'type': kind, 'source': 'sahid4u',
                          'poster': _poster(link)}
    if len(exact) == 1:
        return list(exact.values())
    results = list(items.values())
    if episode and len(results) == 1:
        # Search pages cap the number of results. Look up the full season
        # before deciding whether an explicitly requested episode is missing.
        item = results[0]
        options = seasons(item['url'])
        if season:
            options = [s for s in options if s['season_number'] == _number(season[1])]
        if len(options) == 1:
            for entry in options[0].get('episodes') or episodes(options[0]['url']):
                entry = dict(entry)
                if entry['episode'] == int(episode):
                    entry.update(source='sahid4u', poster=item['poster'],
                                 name=f"{item['name']} · S{options[0]['season_number']} E{int(episode)}")
                    return [entry]
    return results


def _seasons(soup, url):
    options = {}
    for tab in soup.select('.SeasonsList a[data-season]'):
        key = tab['data-season']
        if not re.fullmatch(r'[0-9]{1,12}', key):
            continue
        label = ' '.join(tab.get_text(' ', strip=True).split())
        number = _number(label.removeprefix('الموسم ').strip())
        # The visible /season/ links return 404. Keep the original page and
        # select a tab by its published id, revalidated when it is opened.
        options[key] = {'url': f'{url}#season-{key}', 'name': f'Season {number}' if number else label,
                        'season_number': number}
    return sorted(options.values(), key=lambda s: s['season_number'] or 10000)


def _listing(url):
    if not _title(url):
        raise CatalogueUnavailable('Invalid Shahid4u title')
    return _read(url)


def seasons(url):
    soup = _listing(url)
    rows = _seasons(soup, url)
    if not rows and soup.select_one('.EpisodesList a[href]'):
        rows.append({'name': 'Season 1', 'season_number': 1, 'url': url})
    # The selected tab's episodes are part of the same document. Return them
    # with that tab so a browser can open it even on a different worker.
    active = soup.select_one('.SeasonsList .active a[data-season]')
    current = url + '#season-' + active['data-season'] if active else url
    for row in rows:
        if row['url'] == current:
            entries = _episode_rows(soup.select_one('.EpisodesList'))
            if entries:
                row['episodes'] = entries
    return rows


def episodes(url):
    origin, _, fragment = url.partition('#')
    soup = _listing(origin)
    root = soup.select_one('.EpisodesList')
    active = soup.select_one('.SeasonsList .active a[data-season]')
    if fragment:
        if url not in {s['url'] for s in _seasons(soup, origin)}:
            raise CatalogueUnavailable('Unknown season')
        key = fragment.removeprefix('season-')
        if not (active and active['data-season'] == key and root and root.select_one('a[href]')):
            markup = '\n'.join(tag.string or '' for tag in soup.select('script:not([src])'))
            post = re.search(r"""season:\s*\$\(this\)\.data\(['"]season['"]\)\s*,\s*post_id:\s*['"]?(\d+)""", markup)
            if not post:
                raise CatalogueUnavailable('Missing Shahid4u season metadata')
            try:
                response = httpx.post(SEASON_PAGE, data={'season': key, 'post_id': post[1]},
                                      headers={'Origin': BASE, 'Referer': str(httpx.URL(origin)),
                                               'X-Requested-With': 'XMLHttpRequest'},
                                      follow_redirects=False, timeout=PAGE_TIMEOUT)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise CatalogueUnavailable('Shahid4u season unavailable') from exc
            root = BeautifulSoup(response.content.decode('utf-8', 'replace'), 'html.parser')
    entries = _episode_rows(root)
    if fragment and not entries:
        raise CatalogueUnavailable('Shahid4u returned no episodes for this season')
    return entries


def _episode_rows(root):
    results = {}
    for anchor in root.select('a[href]') if root else []:
        url = _title(anchor['href'])
        label = anchor.get_text(' ', strip=True)
        match = EPISODE.search(label)
        if match and url and '/series/' not in url:
            number = int(match[1])
            results[url] = {'episode': number, 'name': f'Episode {number}', 'type': 'episode', 'url': url}
    return sorted(results.values(), key=lambda e: e['episode'])


def episode_series_info(url):
    soup = _listing(url)
    active = soup.select_one('.SeasonsList .active a[data-season]')
    key = active['data-season'] if active else ''
    current = next((s for s in _seasons(soup, url) if s['url'].endswith('#season-' + key)), None)
    link = soup.select_one('.Terms--Content--Single-begin a[href*="/series/"]')
    series = _title(link['href']) if link else ''
    return {'series': {'name': _series_name(_name(soup)), 'url': series or url}, 'season': current}


def info(url):
    soup = _listing(url)
    return {'title': _name(soup), 'watch_url': url if soup.select_one('.WatchServersList') else None,
            'download_url': url if soup.select_one('.List--Download--Wecima--Single a') else None}


def is_video_file(url):
    parts = urlsplit(url)
    return (parts.scheme == 'https' and parts.netloc == VIDEO_HOST
            and parts.path.lower().endswith('.mp4'))


def watch(url):
    soup = _listing(url)
    servers, downloads = {}, {}
    for element in soup.select('.WatchServersList [data-watch], .WatchServersList iframe[src]'):
        src = player_url(element.get('data-watch') or element.get('src'), url)
        if not src or src in servers:
            continue
        host = urlsplit(src).hostname
        label = f'Server {len(servers) + 1}' if host == PLAYER else host
        servers[src] = {'name': label, 'url': src}
    for link in soup.select('.List--Download--Wecima--Single a[href]'):
        src = player_url(link['href'], url)
        if not src:
            continue
        label = link.get_text(' ', strip=True)
        resolution = re.search(r'\b(\d{3,4})p\b', label, re.I)
        downloads[src] = {'name': label, 'url': src, 'quality': resolution[1] + 'p' if resolution else ''}
    # Some locations can fetch the publisher's MP4 but receive an empty player
    # page. Try the standard edition first and keep the other hosts available.
    files = [entry for src, entry in downloads.items() if is_video_file(src)
             or (urlsplit(src).netloc == PLAYER and 'secure_stream' in parse_qs(urlsplit(src).query))]
    direct = [{**entry, 'name': ('Direct ' + entry['quality']).strip()}
              for entry in sorted(files, key=lambda row: row['quality'] != '720p')]
    return {'title': _name(soup), 'direct_urls': direct, 'servers': list(servers.values()),
            'downloads': list(downloads.values())}

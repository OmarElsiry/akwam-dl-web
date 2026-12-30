"""Small, independent snapshots of the six providers' public browse pages."""
import asyncio
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import zip_longest
from threading import Lock
from urllib.parse import unquote, urlsplit

from . import egydead_ca, mywecima, royaldrama_api, shahid4u_fans
from .akwam_api import AkwamAPI
from .faselhd_api import FaselhdAPI
from .file_choices import TITLE_HOSTS
from .release_quality import camera_release

REFRESH = 15 * 60
RETRY = 2 * 60
MAX_AGE = 24 * 60 * 60
TIMEOUT = 12
LIMIT = 12
IMAGE_HOSTS = {
    'img-akwam.dl365s.com', 'image.tmdb.org', 'egydead.ca', 'faselhd.online',
    'w13.royal-drama.com', *TITLE_HOSTS['wecima'], *TITLE_HOSTS['sahid4u'],
}
logger = logging.getLogger(__name__)


def _image(url):
    if isinstance(url, str) and len(url) <= 2048 and not re.search(r'[\\\x00-\x1f\x7f]', url):
        parts = urlsplit(url)
        if parts.scheme == 'https' and parts.netloc in IMAGE_HOSTS and not parts.fragment:
            return url
    return ''


def _card(source, item):
    """Project catalogue fields only. No player URLs, session data or markup."""
    name = ' '.join(item['name'].split())
    url = item['url']
    kind = item['type']
    if (not name or len(name) > 240 or kind not in ('movie', 'series') or item.get('catalogue_only')
            or len(url) > 2048 or '\\' in url or re.search(r'[\x00-\x1f\x7f]', url)):
        return
    parts = urlsplit(url)
    if camera_release(item) or camera_release(unquote(parts.path)):
        return
    if (parts.scheme != 'https' or parts.netloc not in TITLE_HOSTS[source] or parts.fragment
            or not parts.path.strip('/')):
        return
    if source in ('wecima', 'royaldrama'):
        if parts.path != '/watch.php' or not re.fullmatch(r'vid=[a-zA-Z0-9_-]{1,128}', parts.query):
            return
    elif parts.query:
        return
    if source == 'akwam' and not re.match(rf'^/{kind}/[0-9]+(?:/|$)', parts.path):
        return
    if source == 'sahid4u' and not shahid4u_fans.owns(url):
        return
    if source == 'egydead' and not re.fullmatch(r'/titles/\d+/[\w%-]+', parts.path):
        return
    poster = _image(item.get('poster') or item.get('thumbnail'))
    if not poster:
        return
    card = {'name': name, 'url': url, 'source': source, 'type': kind, 'poster': poster}
    if source == 'faselhd':
        slug = parts.path.strip('/')
        if '/' in slug or not isinstance(item.get('id'), int) or item['id'] <= 0 or item.get('slug') != slug:
            return
        card.update(post_id=item['id'], slug=slug)
    if re.fullmatch(r'(?:19|20)\d{2}', str(item.get('year'))):
        card['year'] = str(item['year'])
    if backdrop := _image(item.get('backdrop')):
        card['backdrop'] = backdrop
    if isinstance(item.get('summary'), str):
        card['summary'] = ' '.join(item['summary'].split())[:420]
    if isinstance(item.get('genres'), list):
        card['genres'] = [g for g in item['genres'][:2] if isinstance(g, str) and 0 < len(g) < 32]
    if kind == 'movie':
        runtime = item.get('runtime')
        duration = re.fullmatch(r'([0-9]):([0-5][0-9]):[0-5][0-9]', item.get('duration') or '')
        if duration:
            runtime = int(duration[1]) * 60 + int(duration[2])
        if isinstance(runtime, int) and 1 <= runtime <= 600:
            card['runtime'] = runtime
    return card


def _sections(source, section, records):
    sections = {}
    seen = set()
    for record in records:
        try:
            card = _card(source, record)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if not card:
            continue
        # Akwam sometimes lists the same Arabic slug in both URI and IRI form.
        identity = unquote(card['url'])
        if identity in seen:
            continue
        key = 'series' if card['type'] == 'series' else 'movies'
        if section == 'arabic' and key == 'movies':
            # The Arabic film category sometimes includes dubbed releases.
            if source == 'akwam' and ('مدبلج' in card['name'] or not re.search('[ء-ي]', card['name'])):
                continue
            key = section
        if section not in (key, 'home', 'trending'):
            continue
        rows = sections.setdefault(key, [])
        if len(rows) < LIMIT:
            seen.add(identity)
            rows.append(card)
    return sections


_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix='discovery')


class Listing:
    """Coalesce concurrent reads of a fixed page. Failed reads never renew saved titles."""
    def __init__(self, fetch):
        self.fetch = fetch
        self.lock = Lock()
        self.next_read = 0
        self.snapshot = None
        self.pending = None

    def read(self, source, section):
        # Share a single future across requests, including callers on different
        # event loops. No threads sit waiting for the same catalogue to load.
        with self.lock:
            if time.time() < self.next_read:
                return
            if not self.pending or self.pending.done():
                self.pending = _pool.submit(self._update, source, section)
            return asyncio.wrap_future(self.pending)

    def _update(self, source, section):
        try:
            sections = _sections(source, section, self.fetch())
            if not sections:
                raise ValueError('Empty listing')
        except Exception as error:
            logger.warning('Discovery unavailable for %s/%s (%s)', source, section, type(error).__name__)
            self.next_read = time.time() + RETRY
            return
        # Use the same expiry second in the process, HTTP cache and browser.
        updated = int(time.time())
        self.snapshot = (updated, sections)
        self.next_read = updated + REFRESH


akwam = AkwamAPI()
faselhd = FaselhdAPI()
# Every upstream request is a fixed public listing, independent of viewer input.
PROVIDERS = {
    'akwam': {key: Listing(partial(akwam.browse, key)) for key in ('movies', 'series', 'arabic')},
    'egydead': {'home': Listing(egydead_ca.homepage)},
    'sahid4u': {key: Listing(partial(shahid4u_fans.browse, key)) for key in ('movies', 'series', 'arabic')},
    'wecima': {
        'movies': Listing(partial(mywecima.browse, 'movies')),
        'series': Listing(partial(mywecima.browse, 'series')),
        'arabic': Listing(partial(mywecima.category, 'arabic-movies')),
    },
    'faselhd': {'trending': Listing(faselhd.get_trending), 'home': Listing(faselhd.get_latest)},
    'royaldrama': {'movies': Listing(royaldrama_api.get_movies), 'series': Listing(royaldrama_api.get_series)},
}


async def discover(source, group='all'):
    pages = PROVIDERS[source]
    if group != 'all':
        pages = {key: page for key, page in pages.items() if (key == 'arabic') == (group == 'arabic')}
    jobs = [job for key, page in pages.items() if (job := page.read(source, key))]
    if jobs:
        timeout = shahid4u_fans.PAGE_TIMEOUT if source == 'sahid4u' else TIMEOUT
        if source == 'akwam' and 'arabic' in pages:
            timeout = 23
        # Keep slow reads running for the next visit after this response times out.
        await asyncio.wait(jobs, timeout=timeout)
    now = int(time.time())
    sections = {}
    partial_result = False
    for page in pages.values():
        snapshot = page.snapshot
        if not snapshot or now - snapshot[0] >= REFRESH:
            partial_result = True
        if not snapshot or now - snapshot[0] >= MAX_AGE:
            continue
        updated, groups = snapshot
        for section, items in groups.items():
            bucket = sections.setdefault(section, {'updated': updated, 'items': []})
            bucket['updated'] = min(bucket['updated'], updated)
            # Interleave the trends and latest feeds without repeating a release.
            unique = {}
            for pair in zip_longest(bucket['items'], items):
                for item in pair:
                    if item:
                        unique.setdefault(item['url'], item)
            bucket['items'] = list(unique.values())[:LIMIT]
    return {'source': source, 'sections': sections, 'partial': partial_result}

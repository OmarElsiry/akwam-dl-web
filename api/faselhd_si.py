"""Match FaselHD series and open the player listed for the exact episode."""
import asyncio
import json
import logging
import re
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

import httpx
import m3u8
from bs4 import BeautifulSoup

from .media_files import MAX_PLAYLIST, check_public_request
from .public_catalogue import CatalogueUnavailable
from .serverless_browser import launch_options


ORIGIN = 'https://www.faselhd.si'
_SERIES = r'/series/[a-z0-9-]{1,160}-([1-9][0-9]{0,9})/'
EPISODE = re.compile(re.escape(ORIGIN) + _SERIES + r'season-([1-9][0-9]{0,3})/episode-([1-9][0-9]{0,4})/')
PLAYER = re.compile(r'https://vidcore\.(?:io|to)/tv/([1-9][0-9]{0,9})/([1-9][0-9]{0,3})/([1-9][0-9]{0,4})'
                    r'\?sub=ar&theme=[0-9a-fA-F]{6}')
_CDN = 'moon.goldenkite.top'
_MASTER = re.compile(r'/vd/[A-Za-z0-9_-]{16,256}/master\.m3u8')
INDEX_PATH = Path(__file__).with_name('faselhd_players.json')


def _name(value):
    return ' '.join(value.casefold().split()) if isinstance(value, str) else ''


def _matching_player(url, episode):
    player = PLAYER.fullmatch(url) if isinstance(url, str) else None
    return player and urlsplit(url).netloc == 'vidcore.io' and player.groups() == episode.groups()


@lru_cache(maxsize=1)
def _index():
    """Preverified public links. No session, media URL or client credentials."""
    pages, players = {}, {}
    try:
        for row in json.loads(INDEX_PATH.read_text(encoding='utf-8')):
            for suffix, url in row['players'].items():
                page = ORIGIN + row['path'] + suffix
                episode = EPISODE.fullmatch(page)
                if not episode or not _matching_player(url, episode):
                    continue
                key = _name(row['title']), str(row['year']), episode[2], episode[3]
                if key in pages and pages[key] != page:
                    raise ValueError('Ambiguous episode index')
                pages[key] = page
                players[page] = url
    except (OSError, TypeError, KeyError, AttributeError, ValueError):
        return {}, {}
    return pages, players


@lru_cache(maxsize=128)
def _series(title, year, time_slot):
    # Only cache the catalogue match. Media URLs expire independently.
    response = httpx.get(ORIGIN + '/api/search/suggest', params={'q': title},
                         headers={'Accept': 'application/json'}, follow_redirects=False, timeout=3)
    response.raise_for_status()
    data = response.json()
    items = data.get('items') if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise CatalogueUnavailable('Unexpected FaselHD search response')
    matches = set()
    for row in items:
        if (isinstance(row, dict) and row.get('type') == 'مسلسل' and str(row.get('year')) == year
                and _name(title) in (_name(row.get('en')), _name(row.get('title')))
                and isinstance(row.get('url'), str) and re.fullmatch(_SERIES, row['url'])):
            matches.add(row['url'])
    return matches.pop() if len(matches) == 1 else None


def find_episode(title, year, season, episode):
    """A missing, ambiguous or slow second listing must leave the original servers intact."""
    if not _name(title) or len(title) > 180 or not season or not episode:
        return None
    page = _index()[0].get((_name(title), str(year), str(season), str(episode)))
    if page:
        return page
    try:
        path = _series(title, str(year), int(time.monotonic() // 600))
    except (httpx.HTTPError, ValueError, CatalogueUnavailable):
        return None
    if path:
        url = f'{ORIGIN}{path}season-{season}/episode-{episode}/'
        if EPISODE.fullmatch(url):
            return url


async def player_url(page):
    """Only open a configured player published for this episode."""
    match = EPISODE.fullmatch(page)
    if not match:
        raise CatalogueUnavailable('Invalid FaselHD episode')
    series, season, episode = match.groups()
    key = f'tv/{series}/{season}/{episode}'
    headers = {'Referer': page, 'Accept': 'application/json'}
    async with httpx.AsyncClient(
            follow_redirects=False, timeout=5, event_hooks={'request': [check_public_request]}) as client:
        response = await client.get(page)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        canonical = soup.select_one('link[rel=canonical]')
        player = soup.select_one('#player[data-type=tv]')
        if (not canonical or canonical.get('href') != page or not player
                or (player.get('data-id'), player.get('data-s'), player.get('data-e')) != match.groups()):
            raise CatalogueUnavailable('FaselHD returned a different episode')

        response = await client.get(f'{ORIGIN}/api/play/{key}', headers=headers)
        response.raise_for_status()
        info = response.json()
        lines = info.get('lines') if isinstance(info, dict) else None
        for line in lines if isinstance(lines, list) else ():
            if (not isinstance(line, dict) or line.get('configured') is not True
                    or line.get('origins') != ['https://vidcore.io'] or not isinstance(line.get('url'), str)):
                continue
            url = line['url']
            if _matching_player(url, match):
                return url
    raise CatalogueUnavailable('No matching FaselHD player')


class Source(NamedTuple):
    master: str
    text: str
    ref: str

    def variants(self):
        """Map each advertised resolution to its original playlist on this worker."""
        variants = {}
        for row in m3u8.loads(self.text, uri=self.master).playlists:
            parts = urlsplit(row.absolute_uri)
            resolution = row.stream_info.resolution
            if (not resolution or parts.scheme != 'https' or parts.netloc != _CDN
                    or not parts.path.startswith('/vd/')):
                raise CatalogueUnavailable('Unexpected FaselHD rendition')
            variants[resolution[1]] = row.absolute_uri
        if not variants:
            raise CatalogueUnavailable('Empty FaselHD playlist')
        return variants


async def _capture(player, page):
    """Observe the player's normal HLS response in an isolated, short-lived context."""
    from playwright.async_api import Error, async_playwright

    async def restrict(route):
        parts = urlsplit(route.request.url)
        if parts.scheme == 'https' and parts.netloc in ('vidcore.io', 'vidcore.to', _CDN):
            await route.continue_()
        else:
            await route.abort()

    def master(response):
        parts = urlsplit(response.url)
        return (response.status == 200 and parts.scheme == 'https' and parts.netloc == _CDN
                and _MASTER.fullmatch(parts.path) and response.frame == tab.main_frame)

    options = await asyncio.to_thread(launch_options)
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch(**options, timeout=8000)
        except Error as exc:
            missing = re.search(r'loading shared libraries: ([\w.-]+)', str(exc))
            logging.getLogger(__name__).warning('FaselHD browser launch failed (bundled=%s, missing=%s)',
                                                bool(options), missing[1] if missing else 'unknown')
            raise
        try:
            tab = await browser.new_page(accept_downloads=False, service_workers='block')
            await tab.context.route('**/*', restrict)
            async with tab.expect_response(master, timeout=15000) as response:
                document = await tab.goto(player, referer=page, wait_until='domcontentloaded', timeout=10000)
                if not document or not document.ok:
                    logging.getLogger(__name__).warning('FaselHD player returned %s', document and document.status)
                    raise CatalogueUnavailable('FaselHD player unavailable')
            result = await response.value
            text = await result.text()
            return Source(result.url, text, tab.url)
        finally:
            await browser.close()


# Only reuse a public player response on the worker that obtained it.
_sources = OrderedDict()
_slots = asyncio.Semaphore(2)


async def playlist(page):
    if not EPISODE.fullmatch(page):
        raise CatalogueUnavailable('Invalid FaselHD episode')
    async with asyncio.timeout(24), _slots:
        cached = _sources.get(page)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        stage = 'listing'
        try:
            player = _index()[1].get(page) or await player_url(page)
            stage = 'player'
            source = await _capture(player, page)
        except Exception as exc:
            # Do not put the signed playlist or player parameters into logs.
            reason = type(exc).__name__
            if isinstance(exc, OSError) and exc.errno:
                reason += f' errno {exc.errno}'
            if isinstance(exc, httpx.HTTPStatusError):
                reason += f' status {exc.response.status_code}'
            logging.getLogger(__name__).warning('FaselHD %s failed (%s)', stage, reason)
            raise
        if (source.ref not in (player, player.replace('://vidcore.io/', '://vidcore.to/'))
                or not source.text.startswith('#EXTM3U') or len(source.text) > MAX_PLAYLIST):
            raise CatalogueUnavailable('Unexpected FaselHD player response')
        await check_public_request(httpx.Request('GET', source.master))
        source.variants()
        _sources[page] = time.monotonic() + 120, source
        _sources.move_to_end(page)
        if len(_sources) > 64:
            _sources.popitem(last=False)
        return source

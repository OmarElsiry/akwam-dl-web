"""Match FaselHD listings and open the player published for the same title."""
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
_FILM = r'[a-z0-9-]{1,160}-([1-9][0-9]{0,9})/'
MOVIE = re.compile(re.escape(ORIGIN) + '/movie/' + _FILM)
WATCH = re.compile(re.escape(ORIGIN) + '/watch/' + _FILM)
PLAYER = re.compile(r'https://vidcore\.(?:io|to)/(movie/[1-9][0-9]{0,9}|'
                    r'tv/[1-9][0-9]{0,9}/[1-9][0-9]{0,3}/[1-9][0-9]{0,4})'
                    r'\?sub=ar&theme=[0-9a-fA-F]{6}')
_CDN = 'moon.goldenkite.top'
_MASTER = re.compile(r'/vd/[A-Za-z0-9_-]{16,256}/master\.m3u8')
INDEX_PATH = Path(__file__).with_name('faselhd_players.json')
MOVIE_INDEX = Path(__file__).with_name('faselhd_movies.json')


def _name(value):
    return ' '.join(value.casefold().split()) if isinstance(value, str) else ''


def _film_name(value):
    # A subtitle separator can disappear on the other FaselHD catalogue.
    # Preserve every word and numeral, including sequel and edition names.
    return ' '.join(re.split(r'[\s:：–—-]+', _name(value))).strip()


def is_player(page):
    return bool(EPISODE.fullmatch(page) or WATCH.fullmatch(page))


def _player_key(page):
    movie = WATCH.fullmatch(page)
    if movie:
        return 'movie/' + movie[1]
    episode = EPISODE.fullmatch(page)
    if episode:
        return 'tv/' + '/'.join(episode.groups())
    raise CatalogueUnavailable('Invalid FaselHD player page')


def _matching_player(url, key):
    player = PLAYER.fullmatch(url) if isinstance(url, str) else None
    return player and urlsplit(url).netloc == 'vidcore.io' and player[1] == key


@lru_cache(maxsize=1)
def _index():
    """Preverified public links. No session, media URL or client credentials."""
    pages, players = {}, {}
    try:
        for row in json.loads(INDEX_PATH.read_text(encoding='utf-8')):
            for suffix, url in row['players'].items():
                page = ORIGIN + row['path'] + suffix
                episode = EPISODE.fullmatch(page)
                if not episode or not _matching_player(url, _player_key(page)):
                    continue
                key = _name(row['title']), str(row['year']), episode[2], episode[3]
                if key in pages and pages[key] != page:
                    raise ValueError('Ambiguous episode index')
                pages[key] = page
                players[page] = url
    except (OSError, TypeError, KeyError, AttributeError, ValueError):
        return {}, {}
    return pages, players


def _suggestions(title):
    response = httpx.get(ORIGIN + '/api/search/suggest', params={'q': title},
                         headers={'Accept': 'application/json'}, follow_redirects=False, timeout=3)
    if response.status_code != 200:
        raise CatalogueUnavailable('FaselHD search unavailable')
    data = response.json()
    items = data.get('items') if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise CatalogueUnavailable('Unexpected FaselHD search response')
    return items


@lru_cache(maxsize=128)
def _series(title, year, time_slot):
    # Only cache the catalogue match. Media URLs expire independently.
    matches = set()
    for row in _suggestions(title):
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


class Movie(NamedTuple):
    title: str
    year: str
    page: str
    poster: str
    aliases: tuple[str, ...] = ()

    @property
    def watch(self):
        return self.page.replace('/movie/', '/watch/', 1)

    def card(self):
        return {'name': f'فيلم {self.title} {self.year} مترجم', 'year': self.year, 'type': 'movie',
                'source': 'faselhd', 'url': self.page, 'slug': self.page, 'id': 0,
                'thumbnail': self.poster or None}

    def has_alias(self, title):
        # Japanese long o can be written with a macron or as "ou". Compare
        # only names published on the movie's own structured-data record.
        key = _film_name(title).replace('ō', 'ou')
        return any(key == _film_name(alias).replace('ō', 'ou') for alias in self.aliases)


def _movie(row):
    if not isinstance(row, dict) or row.get('type') not in ('فيلم', 'أنمي'):
        return None
    name = row.get('en') or row.get('title')
    year, path = str(row.get('year')), row.get('url')
    if (not _name(name) or len(name) > 180 or not re.fullmatch(r'(?:19|20)[0-9]{2}', year)
            or not isinstance(path, str) or not MOVIE.fullmatch(ORIGIN + path)):
        return None
    poster = row.get('poster')
    if not isinstance(poster, str) or not re.fullmatch(r'https://image\.tmdb\.org/t/p/w92/[a-zA-Z0-9]+\.jpg', poster):
        poster = ''
    aliases = row.get('aliases')
    if isinstance(aliases, str):
        aliases = [aliases]
    names = tuple(s.strip() for s in aliases if _name(s) and len(s) <= 180) if isinstance(aliases, list) else ()
    return Movie(name.strip(), year, ORIGIN + path, poster, names)


@lru_cache(maxsize=1)
def _movie_index():
    """Keep film IDs separate from TV IDs. A damaged entry cannot change the episode index."""
    movies, players = {}, {}
    try:
        rows = json.loads(MOVIE_INDEX.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}, {}
    for row in rows if isinstance(rows, list) else ():
        movie = _movie(row)
        if movie and _matching_player(row.get('player'), _player_key(movie.watch)):
            movies[movie.page] = movie
            players[movie.watch] = row['player']
    return movies, players


@lru_cache(maxsize=256)
def _movie_matches(title, time_slot, year=None):
    # Exact matches only. A sequel, remake or similar suggestion is not
    # a substitute when a mirror for the selected movie has expired.
    matches = {}
    anime = {}
    for row in _suggestions(title):
        movie = _movie(row)
        if not movie or (year and movie.year != year):
            continue
        if _film_name(title) in (_film_name(movie.title), _film_name(row.get('title'))):
            matches[movie.page] = movie
        if year and row['type'] == 'أنمي':
            anime[movie.page] = movie
    # Anime series share the same search label. _movie requires /movie/
    # and a single candidate for this year must confirm any alternate title.
    if not matches and len(anime) == 1:
        candidate = next(iter(anime.values()))
        published = _movie_page(candidate.page, timeout=3)
        if (published and published.year == year and _film_name(published.title) == _film_name(candidate.title)
                and published.has_alias(title)):
            matches[published.page] = published._replace(poster=candidate.poster)
    return tuple(matches.values())


def movies(title, *, indexed_only=False, year=None):
    if not _film_name(title) or len(title) > 180:
        return []
    listed = [m for m in _movie_index()[0].values()
              if (not year or m.year == year) and (_film_name(m.title) == _film_name(title)
                                                    or (year and m.has_alias(title)))]
    if listed or indexed_only:
        return listed
    try:
        return _movie_matches(title, int(time.monotonic() // 600), year)
    except (httpx.HTTPError, ValueError, CatalogueUnavailable):
        return []


def find_movie(title, year):
    matches = movies(title, year=str(year))
    return matches[0].watch if len(matches) == 1 else None


def _movie_page(page, *, timeout=5):
    """Verify the canonical page, watch link and structured movie record together."""
    if not MOVIE.fullmatch(page):
        return None
    response = httpx.get(page, follow_redirects=False, timeout=timeout)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, 'html.parser')
    canonical = soup.select_one('link[rel=canonical]')
    link = soup.select_one('a.js-watch[href]')
    if not canonical or canonical.get('href') != page or not link:
        return None
    if link['href'].split('#')[0] != urlsplit(page).path.replace('/movie/', '/watch/', 1):
        return None
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            row = json.loads(tag.string or '{}')
        except ValueError:
            continue
        if isinstance(row, dict) and row.get('@type') == 'Movie' and row.get('url') == page:
            return _movie({'type': 'فيلم', 'title': row.get('name'), 'url': urlsplit(page).path,
                           'year': str(row.get('datePublished'))[:4], 'aliases': row.get('alternateName')})


def movie_detail(page):
    """Read a public film card directly when the first FaselHD catalogue has no result."""
    try:
        movie = _movie_index()[0].get(page) or _movie_page(page)
    except (httpx.HTTPError, ValueError):
        return None
    if movie:
        card = movie.card()
        return {**card, 'title': card['name'], 'server_status': 'available', 'downloads': [],
                'servers': [{'index': 0, 'post_id': 0, 'name': 'FaselHD · VidCore', 'embed_url': movie.watch}]}


async def player_url(page):
    """Confirm the watch page, content type and player ID before using a published line."""
    key = _player_key(page)
    film = WATCH.fullmatch(page)
    headers = {'Referer': page, 'Accept': 'application/json'}
    async with httpx.AsyncClient(
            follow_redirects=False, timeout=5, event_hooks={'request': [check_public_request]}) as client:
        response = await client.get(page)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        canonical = soup.select_one('link[rel=canonical]')
        if film:
            expected = page.replace('/watch/', '/movie/', 1)
            player = soup.select_one('#player[data-type=movie]')
            if (not canonical or canonical.get('href') != expected or not player
                    or player.get('data-id') != film[1] or player.get('data-url') != urlsplit(expected).path):
                raise CatalogueUnavailable('FaselHD returned a different movie')
        else:
            player = soup.select_one('#player[data-type=tv]')
            if (not canonical or canonical.get('href') != page or not player
                    or (player.get('data-id'), player.get('data-s'), player.get('data-e')) != EPISODE.fullmatch(page).groups()):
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
            if _matching_player(url, key):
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
        # Only the master is needed to identify the stream. The viewer will
        # choose the rendition and fetch its fragments after resolution.
        if parts.scheme == 'https' and (parts.netloc in ('vidcore.io', 'vidcore.to')
                                        or (parts.netloc == _CDN and _MASTER.fullmatch(parts.path))):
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


def expire_playlist(page, master):
    """Forget a rejected URL without discarding a newer player session."""
    current = _sources.get(page)
    if current and current[1].master == master:
        _sources.pop(page, None)


async def playlist(page):
    if not is_player(page):
        raise CatalogueUnavailable('Invalid FaselHD player page')
    async with asyncio.timeout(24), _slots:
        cached = _sources.get(page)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        stage = 'listing'
        try:
            index = _movie_index if WATCH.fullmatch(page) else _index
            player = index()[1].get(page) or await player_url(page)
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

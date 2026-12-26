"""Subtitled film mirrors published by the FaselHD video archive."""
import json
import re
import time
from datetime import date
from functools import lru_cache
from pathlib import Path

import httpx
from bs4 import BeautifulSoup


ORIGIN = 'https://www.fasel-hd.com'
INDEX = Path(__file__).with_name('faselhd_archive.json')
VIDEO = re.compile(re.escape(ORIGIN) + r'/video/watch-[a-z0-9-]{1,220}-translated/')
FRAME = re.compile(re.escape(ORIGIN) + r'/embed/[1-9][0-9]{0,9}/')
PLAYER = re.compile(r'https://w\.aflamy\.pro/albaplayer/[a-z0-9-]{1,220}/?')
MIRROR = re.compile(r'https://mp4plus\.(?:cyou|space|org)/embed-[a-zA-Z0-9]{12}\.html')


def name(value):
    return ' '.join(re.findall(r'[^\W_]+', value.casefold())) if isinstance(value, str) else ''


@lru_cache(maxsize=1)
def _index():
    """Cache catalogue pages and stable embed links only, never a resolved file."""
    try:
        rows = json.loads(INDEX.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    matches = {}
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        title, year = name(row.get('title')), str(row.get('year'))
        if not title or not re.fullmatch(r'(?:19|20)[0-9]{2}', year):
            continue
        if not all(isinstance(row.get(k), str) and pattern.fullmatch(row[k])
                   for k, pattern in [('page', VIDEO), ('embed', FRAME), ('mirror', MIRROR)]):
            continue
        key = title, year
        if key in matches:
            matches[key] = None
        else:
            matches[key] = row
    return matches


def verify(title, year, client, *, deadline=None):
    label = name(f'فيلم {title} {year} مترجم')

    def read(url, **kwargs):
        if deadline is not None:
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise TimeoutError('FaselHD archive timed out')
            kwargs['timeout'] = min(2.5, seconds)
        response = client.get(url, **kwargs)
        response.raise_for_status()
        return BeautifulSoup(response.content.decode('utf-8'), 'html.parser')

    def frame(soup, pattern):
        values = [tag['src'] for tag in soup.select('iframe[src]') if pattern.fullmatch(tag['src'])]
        if len(values) != 1:
            raise ValueError('Unknown or ambiguous FaselHD iframe')
        return values[0]

    def confirm(soup, tag):
        canonical = soup.select_one('link[rel=canonical]')
        heading = soup.select_one(tag)
        if (not canonical or canonical.get('href') != page or not heading
                or name(heading.get_text(' ', strip=True)) != label):
            raise ValueError('FaselHD returned a different release')

    search = read(ORIGIN + '/', params={'s': name(title)})
    pages = {a['href'] for a in search.select('a[href]') if VIDEO.fullmatch(a['href'])
             and name(a.get_text(' ', strip=True)) == label}
    if len(pages) != 1:
        raise ValueError(f'Missing or ambiguous archive result for {title} ({year})')
    page = pages.pop()
    detail = read(page)
    confirm(detail, 'h1')
    embed = frame(detail, FRAME)
    wrapper = read(embed)
    confirm(wrapper, 'title')
    player = read(frame(wrapper, PLAYER))
    if not player.title or name(player.title.get_text(strip=True).split('–')[0]) != label:
        raise ValueError('The embedded player does not identify the requested subtitled release')
    mirror = frame(player, MIRROR)
    return {'title': title, 'year': year, 'page': page, 'embed': embed,
            'mirror': mirror, 'checked': date.today().isoformat()}


@lru_cache(maxsize=128)
def _discover(title, year, time_slot):
    # A newly published film may not have been in either index at build time.
    # Keep the original players available if the archive is slow or ambiguous.
    try:
        with httpx.Client(follow_redirects=False) as client:
            return verify(title, year, client, deadline=time.monotonic() + 4)['mirror']
    except (ValueError, httpx.HTTPError, TimeoutError):
        return None


def find_movie(title, year, *, discover=False):
    key = name(title), str(year)
    if key in _index():
        row = _index()[key]
        return row['mirror'] if row else None
    if discover and key[0] and len(title) <= 180 and re.fullmatch(r'(?:19|20)[0-9]{2}', key[1]):
        return _discover(title, key[1], int(time.monotonic() // 600))


def movie_detail(page):
    """Open a checked archive page independently of any other catalogue entry."""
    if not VIDEO.fullmatch(page):
        return None
    for row in _index().values():
        if row and row['page'] == page:
            title = f"فيلم {row['title']} {row['year']} مترجم"
            server = {'index': 0, 'post_id': 0, 'name': 'FaselHD archive · MP4Plus',
                      'embed_url': row['mirror']}
            return {'title': title, 'name': title, 'type': 'movie', 'year': row['year'], 'id': 0,
                    'slug': page, 'url': page, 'source': 'faselhd', 'thumbnail': None, 'downloads': [],
                    'server_status': 'available', 'servers': [server]}


def movie_cards(title):
    """Supply exact matches when the main catalogue omits a film."""
    query = name(title)
    for (key, year), row in _index().items():
        if row and key == query:
            yield {'name': f"فيلم {row['title']} {year} مترجم", 'type': 'movie', 'year': year,
                   'url': row['page'], 'slug': row['page'], 'id': 0, 'source': 'faselhd', 'thumbnail': None}


def public_listing(title, year):
    row = _index().get((name(title), str(year)))
    return row['page'] if row else None

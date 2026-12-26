"""Read public player configurations without running third-party scripts."""
import asyncio
import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from fastapi import HTTPException
from yt_dlp.utils import PACKED_CODES_RE, decode_packed_codes

from .media_files import check_public_request
from .public_catalogue import CatalogueUnavailable
from .shahid4u_fans import BASE as SHAHID_CATALOGUE, PLAYER

UQLOAD = {'uqload.is', 'uqload.vc', 'uqload.com', 'uqload.bz', 'uqload.cx'}
SHAHID_PLAYERS = {'edn_player', 'mycimafsd', 'vidoneplayer'}
UQ_PATH = re.compile(r'/(?:embed-([a-zA-Z0-9_-]{1,64})\.html|e/([a-zA-Z0-9_-]{1,64})(?:\.html|/)?)')
HG_PATH = re.compile(r'/e/([a-zA-Z0-9]{12})/?')
HG_PLAYERS = ('https://audinifer.com', 'https://vibuxer.com')
STREAMWISH = 'streamwish.fun'


def is_shahid_link(url, names):
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc != PLAYER or p.path not in ('', '/') or p.fragment:
        return False
    if not p.query or len(p.query) > 4096:
        return False
    params = parse_qs(p.query, keep_blank_values=True)
    return len(params) == 1 and any(len(params.get(k, ())) == 1 and params[k][0] for k in names)


def _read(response):
    if response.status_code != 200 or response.headers.get('cf-mitigated') == 'challenge':
        raise CatalogueUnavailable('Player unavailable')
    return BeautifulSoup(response.content.decode('utf-8', 'replace'), 'html.parser')


def shahid_media(url):
    """The player stores its active source as a JSON string, sometimes with escaped slashes."""
    if not is_shahid_link(url, SHAHID_PLAYERS):
        raise CatalogueUnavailable('Invalid player')
    # Like the catalogue iframe, send the public referring origin. The bare
    # player URL otherwise redirects to an unrelated home page.
    soup = _read(httpx.get(url, headers={'Referer': SHAHID_CATALOGUE + '/'},
                           timeout=7, follow_redirects=False))
    for script in soup.select('script:not([src])'):
        match = re.search(r'\b(?:const|let|var)\s+videoUrl\s*=\s*', script.string or '')
        if match:
            try:
                raw, _ = json.JSONDecoder().raw_decode(script.string, match.end())
            except ValueError:
                continue
            if isinstance(raw, str):
                target = urljoin(url, raw)
                parts = urlsplit(target)
                if parts.scheme == 'https' and parts.hostname and not parts.username and not parts.password:
                    return target, f'https://{PLAYER}/'
    raise CatalogueUnavailable('No published video source')


def _player_scripts(soup):
    for script in soup.select('script:not([src])'):
        text = script.string or ''
        if len(text) > 65536:
            continue
        if 'eval(function(p,a,c,k,e,' in text:
            # yt-dlp expands only the script's dictionary. Never evaluate the script.
            fields = re.search(PACKED_CODES_RE, text)
            if (not fields or len(fields[2]) > 2 or len(fields[3]) > 4
                    or not 2 <= int(fields[2]) <= 62 or int(fields[3]) > 2048
                    or max(map(len, fields[4].split('|'))) > 1024):
                continue
            try:
                text = decode_packed_codes(text)
            except (ValueError, IndexError, AttributeError, TypeError):
                continue
        yield text


def _uqload_page(url, client):
    # A catalogue link may redirect to the host's current domain. Keep
    # redirects on Uqload and verify the requested video id at every hop.
    requested = None
    for _ in range(3):
        parts = urlsplit(url)
        path = UQ_PATH.fullmatch(parts.path)
        if parts.scheme != 'https' or parts.netloc not in UQLOAD or not path:
            break
        code = path[1] or path[2]
        if requested is not None and code != requested:
            break
        requested = code
        response = client.get(url)
        if response.has_redirect_location:
            url = urljoin(url, response.headers['location'])
            continue
        soup = _read(response)
        # /e/ links use the public Play button. Send only its embed form.
        form = soup.select_one('form[action="/dl"][method="POST" i]')
        if form:
            fields = {i['name']: i.get('value', '') for i in form.select('input[name]')}
            if (fields.get('op') != 'embed' or fields.get('file_code') != code
                    or set(fields) - {'op', 'file_code', 'auto', 'referer'}):
                break
            response = client.post(urljoin(url, '/dl'), data=fields,
                                   headers={'Origin': 'https://' + parts.netloc, 'Referer': url})
            soup = _read(response)
        return soup, str(response.url)
    raise CatalogueUnavailable('Invalid Uqload player')


def uqload_media(url):
    with httpx.Client(follow_redirects=False, timeout=httpx.Timeout(6, connect=3)) as client:
        soup, ref = _uqload_page(url, client)
    for script in _player_scripts(soup):
        match = re.search(r"""["']?sources["']?\s*:\s*\[\s*\{\s*["']?file["']?\s*:\s*["']([^"']+)""", script)
        if not match:
            continue
        source = urljoin(ref, match[1].replace(r'\/', '/'))
        p = urlsplit(source)
        if (p.scheme == 'https' and p.hostname and not p.username and not p.password and
                any(p.hostname == h or p.hostname.endswith('.' + h) for h in UQLOAD)):
            return source, ref
    raise CatalogueUnavailable('No published Uqload source')


def _hg_sources(soup, keys):
    """Read the playlist alternatives in player preference order."""
    for script in _player_scripts(soup):
        match = re.search(r'\b(?:var|const|let)\s+links\s*=\s*', script)
        if not match:
            continue
        try:
            links, _ = json.JSONDecoder().raw_decode(script, match.end())
        except (ValueError, RecursionError):
            continue
        if not isinstance(links, dict):
            continue
        for key in keys:
            source = links.get(key)
            if not isinstance(source, str):
                continue
            try:
                p = urlsplit(source)
            except ValueError:
                continue
            if (p.scheme == 'https' and p.hostname and p.netloc.lower() == p.hostname and not p.fragment
                    and f'/{key}/' in p.path and p.path.endswith(('/master.txt', '/master.m3u8'))):
                yield source


async def _live_master(client, source, ref, origin):
    """Reject stalled playlists and 200 responses that are actually HTML errors."""
    try:
        async with asyncio.timeout(2.5):
            async with client.stream('GET', source, headers={'Referer': ref, 'Origin': origin}) as r:
                if r.status_code == 200:
                    first = await anext(r.aiter_bytes(128), b'')
                    return first.lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'#EXTM3U')
    except (httpx.HTTPError, HTTPException, TimeoutError):
        pass
    return False


async def streamwish_media(url):
    """Use the public watch page for the exact file published by the catalogue."""
    parts = urlsplit(url)
    path = HG_PATH.fullmatch(parts.path)
    if parts.scheme != 'https' or parts.netloc != STREAMWISH or not path:
        raise CatalogueUnavailable('Invalid Streamwish player')
    origin = f'https://{STREAMWISH}'
    ref = f'{origin}/{path[1]}'
    # The embed can redirect to a different player. The watch page lists
    # the original HLS masters, some of which now return a 404 or hang.
    async with httpx.AsyncClient(follow_redirects=False, timeout=httpx.Timeout(4, connect=2),
                                 event_hooks={'request': [check_public_request]}) as client:
        soup = _read(await client.get(ref))
        for source in _hg_sources(soup, ('hls3', 'hls2')):
            if urlsplit(source).path.split('/')[-2] != path[1] + '_n':
                continue
            if await _live_master(client, source, ref, origin):
                return source, ref
    raise CatalogueUnavailable('No available Streamwish source')


async def hg_media(url):
    """HGCloud sends visitors to one of its player pages with the same video ID."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != 'hgcloud.to' or not HG_PATH.fullmatch(parts.path):
        raise CatalogueUnavailable('Invalid HGCloud player')
    async with httpx.AsyncClient(follow_redirects=False, timeout=httpx.Timeout(4, connect=2),
                                 event_hooks={'request': [check_public_request]}) as client:
        for origin in HG_PLAYERS:
            ref = origin + parts.path
            try:
                soup = _read(await client.get(ref))
            except (httpx.HTTPError, HTTPException, CatalogueUnavailable):
                continue
            sources = list(dict.fromkeys(_hg_sources(soup, ('hls3', 'hls2'))))
            for source in sources[:2]:
                if await _live_master(client, source, ref, origin):
                    return source, ref
            # Both player pages publish the same pair of files. Leave
            # enough time for the next server on the title page.
            if sources:
                break
    raise CatalogueUnavailable('No published HGCloud source')


def resolver(url):
    parts = urlsplit(url)
    if parts.hostname == PLAYER:
        return shahid_media
    if parts.hostname in UQLOAD and UQ_PATH.fullmatch(parts.path):
        return uqload_media
    if parts.hostname == 'hgcloud.to' and HG_PATH.fullmatch(parts.path):
        return hg_media
    if parts.hostname == STREAMWISH and HG_PATH.fullmatch(parts.path):
        return streamwish_media

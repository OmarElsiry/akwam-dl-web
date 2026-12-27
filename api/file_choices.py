"""Downloadable editions of a provider title. Export catalogue links, never CDN sessions."""
import asyncio
import re
from collections import defaultdict
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from fastapi import HTTPException

from . import catalogue_players, faselhd_archive, faselhd_si, mywecima, shahid4u_fans, streamtape
from .akwam_api import PAGE_HOSTS as AKWAM_PAGE_HOSTS
from .egydead_api import ARCHIVE_HOSTS
from .media_files import inspect_media
from .provider_links import web_link
from .video_resolver import VIDARA_EMBED, media_extension


TITLE_HOSTS = {
    'akwam': AKWAM_PAGE_HOSTS,
    'egydead': ARCHIVE_HOSTS | {'egydead.ca', 'www.egydead.ca', 'tv11.egydead.live'},
    'sahid4u': {'shfu.cam', 'shahied4u.info', 'shahid4u2.net', 'sahid4u.com',
                urlsplit(shahid4u_fans.BASE).hostname},
    'wecima': {'wecima.tips', 'wecima.cx', 'wecima.click'} |
              {urlsplit(origin).hostname for origin in (*mywecima.ORIGINS, *mywecima.PREVIOUS)},
    'faselhd': {'faselhd.rip', 'faselhd.online'},
    'royaldrama': {'w13.royal-drama.com', 'e.royal-drama.com', 'w8.royal-drama.com',
                   'w9.royal-drama.com', 'royal-drama.com'},
}


def check_title(provider, url, post_id=0):
    """Links can select a catalogue item. They cannot supply a player URL or cookies."""
    if provider == 'faselhd' and not url and 0 < post_id <= 9999999999:
        return
    if provider == 'faselhd' and (faselhd_si.MOVIE.fullmatch(url) or faselhd_archive.VIDEO.fullmatch(url)):
        return
    try:
        parts = urlsplit(url)
        if (len(url) <= 2048 and parts.scheme == 'https' and not parts.fragment
                and parts.netloc in TITLE_HOSTS.get(provider, ()) and parts.path.startswith('/')
                and '\\' not in url and not re.search(r'[\x00-\x1f\x7f]', url)):
            if provider in ('royaldrama', 'wecima') and parts.path == '/watch.php':
                if re.fullmatch(r'vid=[a-zA-Z0-9_-]{1,128}', parts.query):
                    return
            elif provider == 'akwam':
                if re.match(r'^/(?:movie|episode)/\d+(?:/|$)', parts.path):
                    return
            elif not parts.query and parts.path.strip('/'):
                return
    except ValueError:
        pass
    raise HTTPException(400, 'Invalid provider title')


def quality_label(value):
    text = str(value or '').lower().strip()
    if re.search(r'\b4k\b', text):
        return '2160p'
    match = re.search(r'(?<!\d)([1-9]\d{2,3})\s*p\b', text)
    if not match:
        match = re.fullmatch(r'([1-9]\d{2,3})', text)
    return f'{match[1]}p' if match else ''


def akwam_choices(rows):
    choices = []
    for row in rows:
        page = row.get('download_url') or row.get('watch_url') or row.get('link_id', '')
        if not page.startswith(('https://', 'http://')):
            page = 'https://' + page
        try:
            parts = urlsplit(page)
        except ValueError:
            continue
        if (parts.netloc not in TITLE_HOSTS['akwam']
                or not re.match(r'^/(download|watch|link)/\d+', parts.path)):
            continue
        label = quality_label(row.get('quality'))
        query = {'url': page}
        if label:
            query['quality'] = label
            if parts.path.startswith('/download/') and row.get('watch_url'):
                query['watch'] = row['watch_url']
        choices.append({
            'quality': label or 'Original',
            'size': row.get('size') or '',
            'url': '/api/akwam-stream?' + urlencode(query),
        })
    return choices


def _priority(url):
    host = urlsplit(url).hostname or ''
    if media_extension(url) or host == 'egybestvid.com' or catalogue_players.is_shahid_link(
            url, {'edn_player', 'secure_stream'}):
        return 0
    # These mirrors expose seekable files without a rendered player. They can
    # have different resolutions even if the catalogue gives neither a label.
    if (host in ('www.mp4upload.com', 'mp4upload.com', 'mp4plus.org')
            or faselhd_archive.MIRROR.fullmatch(url)
            or catalogue_players.resolver(url) in (catalogue_players.hg_media, catalogue_players.streamwish_media)
            or (host in catalogue_players.UQLOAD and urlsplit(url).path.startswith('/embed-'))):
        return 1
    if faselhd_si.WATCH.fullmatch(url) or streamtape.EMBED.fullmatch(url):
        return 1.5
    if VIDARA_EMBED.fullmatch(url):
        return 1.8
    if host.split('.')[0] in ('uqload', 'govid') or host in {'vidara.to', catalogue_players.PLAYER}:
        return 2
    if faselhd_si.EPISODE.fullmatch(url):
        return 2.5
    if host == 'voe.sx' or host.startswith('vidmoly.'):
        return 3
    if host == 'ok.ru':
        return 4
    return 5


def file_groups(detail, page_url):
    """Group matching hosts by published resolution and keep alternates for retries."""
    groups = defaultdict(dict)
    seen = {}
    for key in ('direct_urls', 'servers', 'downloads'):
        for entry in detail.get(key) or []:
            if isinstance(entry, str):
                entry = {'url': entry}
            if not isinstance(entry, dict):
                continue
            raw = entry.get('embed_url') or entry.get('url')
            if not isinstance(raw, str):
                continue
            url = web_link(raw, page_url)
            if not url or url == page_url:
                continue
            parts = urlsplit(url)
            if (not parts.hostname or parts.hostname.endswith('.strmup.cc') or parts.hostname == 'strmup.cc'
                    or (key == 'downloads' and parts.hostname == urlsplit(page_url).hostname
                        and not media_extension(url))):
                continue
            label = quality_label(entry.get('resolution') or entry.get('quality')) or quality_label(entry.get('name'))
            if url in seen:
                if not label or seen[url]:
                    continue
                groups[''].pop(url, None)
            seen[url] = label
            groups[label][url] = entry.get('size') or ''
    return {q: sorted(rows.items(), key=lambda item: _priority(item[0]))
            for q, rows in groups.items() if rows}


def link(provider, page, post_id, target, label, variant=None):
    parts = urlsplit(target)
    params = {'url': page, 'host': parts.hostname}
    if catalogue_players.is_shahid_link(target, catalogue_players.SHAHID_PLAYERS):
        # Several unrelated players share this domain. Keep just the player
        # name so a refresh still selects the right one without retaining a token.
        params['player'] = next(iter(parse_qs(parts.query)))
    if post_id:
        params['post_id'] = post_id
    if label:
        params['quality'] = label
    if variant:
        params['height'] = variant
    return '/api/download/title/' + provider + '?' + urlencode(params)


async def inspect_choices(provider, page, post_id, groups, resolve):
    """Try one working mirror per edition. Bound time spent on broken hosts."""
    # FaselHD can publish many expired, unlabelled mirrors for one title.
    # Leave enough time for the listed browser player after faster mirrors fail.
    fasel = provider == 'faselhd'

    def browser_player(url):
        return faselhd_si.is_player(url) or streamtape.EMBED.fullmatch(url)

    has_player = fasel and any(browser_player(url) for rows in groups.values() for url, _ in rows)
    deadline = asyncio.get_running_loop().time() + (17 if fasel and not has_player else 38)
    slots = asyncio.Semaphore(2)

    async def inspect_target(label, target, size):
        async with slots:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                return []
            try:
                if has_player:
                    timeout = 27 if browser_player(target) else 7
                else:
                    timeout = 6 if fasel and _priority(target) > 1 else 23
                async with asyncio.timeout(min(remaining, timeout)):
                    media, headers, cookies, hint = await resolve(target, page)
                    files = await inspect_media(media, headers, cookies)
            except (HTTPException, httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError):
                return []
        choices = []
        for file in files:
            # A published 720p widescreen file can be cropped to 1280×536.
            # Adaptive renditions always use their actual playlist height.
            quality = (quality_label(file.get('variant')) or label or quality_label(hint)
                       or quality_label(file.get('height')) or 'Original')
            choices.append({
                'quality': quality, 'size': size, 'bytes': file.get('bytes'),
                'url': link(provider, page, post_id, target, label, file.get('variant'))
            })
        return choices

    async def inspect_group(label):
        mirrors = groups[label]
        if not label and len(mirrors) >= 2 and _priority(mirrors[1][0]) <= 1:
            first, second = await asyncio.gather(*(inspect_target(label, *m) for m in mirrors[:2]))
            if first or second:
                return first + second
            mirrors = mirrors[2:]
        for mirror in mirrors:
            choices = await inspect_target(label, *mirror)
            if choices:
                return choices
        return []

    # A broken file host must not starve the other labelled editions. Include the
    # player too, as it may have more renditions than the provider's download page.
    labels = sorted(groups, key=lambda q: -int(q[:-1] or '0'))
    order = list(labels)
    if '' in order:
        order.remove('')
        order.insert(1, '')
    results = dict(zip(order, await asyncio.gather(*(inspect_group(q) for q in order))))
    choices = {}
    labelled_sizes = {row['bytes'] for label in labels if label for row in results[label] if row['bytes']}
    for label in labels:
        for file in results[label]:
            # The Shahid4u player and the labelled download can point to the
            # same cropped MP4 (e.g. 1280×532 published as 720p).
            if provider == 'sahid4u' and not label and file['bytes'] in labelled_sizes:
                continue
            choices.setdefault(file['quality'], file)
    return sorted(choices.values(), key=lambda row: -int(quality_label(row['quality'])[:-1] or '0'))

"""Read a FaselHD-listed Streamtape player's own MP4 source."""
import asyncio
import logging
import re
import time
from collections import OrderedDict
from urllib.parse import parse_qs, urlsplit
from weakref import WeakValueDictionary

import httpx

from .media_files import check_public_request
from .public_catalogue import CatalogueUnavailable
from .serverless_browser import launch_options


EMBED = re.compile(r'https://streamtape\.cc/e/([A-Za-z0-9_-]{8,32})/?')
_CDN = re.compile(r'[0-9]{1,20}\.tapecontent\.net')
_slots = asyncio.Semaphore(2)
_log = logging.getLogger(__name__)
_sources = OrderedDict()
_opening = WeakValueDictionary()


def _player_file(file_id, source):
    ref = urlsplit(source)
    if not (ref.scheme == 'https' and ref.netloc == 'streamtape.cc' and ref.path == '/get_video'
            and parse_qs(ref.query).get('id') == [file_id]):
        raise CatalogueUnavailable('Unexpected Streamtape file')
    return source


async def browser_file(page):
    """Let the viewer follow the player's redirect in their own connection."""
    match = EMBED.fullmatch(page)
    if not match:
        raise CatalogueUnavailable('Invalid Streamtape player')
    async with asyncio.timeout(20), _slots:
        return _player_file(match[1], await _source(page))


async def _video_url(page, file_id, source):
    """Follow the player's media redirect only for the requested video."""
    _player_file(file_id, source)
    headers = {'Referer': page, 'Origin': 'https://streamtape.cc', 'Range': 'bytes=0-65535'}
    async with httpx.AsyncClient(follow_redirects=False, timeout=5, headers=headers,
                                 event_hooks={'request': [check_public_request]}) as client:
        async with client.stream('GET', source) as response:
            target = response.headers.get('location', '')
            parts = urlsplit(target)
            if (response.status_code not in (301, 302, 303, 307, 308) or parts.scheme != 'https'
                    or not _CDN.fullmatch(parts.netloc) or not parts.path.startswith(f'/radosgw/{file_id}/')):
                _log.warning('Streamtape did not return a matching file (HTTP %d)', response.status_code)
                raise CatalogueUnavailable('Unexpected Streamtape redirect')
        async with client.stream('GET', target) as response:
            if (response.status_code in (200, 206)
                    and response.headers.get('content-type', '').split(';')[0].lower() == 'video/mp4'
                    and (await anext(response.aiter_bytes(12), b''))[4:8] == b'ftyp'):
                return target
            _log.warning('Streamtape did not return MP4 data (HTTP %d)', response.status_code)
            raise CatalogueUnavailable('Unavailable Streamtape media')


async def _source(url):
    from playwright.async_api import TimeoutError as PlaywrightTimeout, async_playwright

    async def restrict(route):
        parts = urlsplit(route.request.url)
        # Read the video element first. The worker checks the redirect and
        # file bytes itself, without requiring a browser MP4 decoder.
        if (parts.scheme == 'https' and parts.netloc in ('streamtape.cc', 'thumb.tapecontent.net')
                and route.request.resource_type != 'media'):
            await route.continue_()
        else:
            await route.abort()

    options = await asyncio.to_thread(launch_options)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(**options, timeout=7000)
        try:
            tab = await browser.new_page(accept_downloads=False, service_workers='block')
            await tab.context.route('**/*', restrict)
            document = await tab.goto(url, wait_until='domcontentloaded', timeout=7000)
            if not document or not document.ok or tab.url != url:
                _log.warning('Streamtape player unavailable (HTTP %s)', document and document.status)
                raise CatalogueUnavailable('Streamtape player unavailable')
            video = tab.locator('video#mainvideo')
            await video.wait_for(state='visible', timeout=3000)
            box = await video.bounding_box()
            if not box:
                raise CatalogueUnavailable('Streamtape player unavailable')
            # Some pages show a play overlay before the video controls.
            for _ in range(2):
                await tab.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                try:
                    await tab.wait_for_function('document.querySelector("#mainvideo").src', timeout=1800)
                    return await video.evaluate('v => v.currentSrc || v.src')
                except PlaywrightTimeout:
                    continue
            raise CatalogueUnavailable('No Streamtape media was published')
        finally:
            await browser.close()


def expire(url, target):
    current = _sources.get(url)
    if current and current[1] == target:
        _sources.pop(url, None)


async def media(url, *, expired=None):
    """Reuse a file only on the worker which opened it, including after a seek."""
    match = EMBED.fullmatch(url)
    if not match:
        raise CatalogueUnavailable('Invalid Streamtape player')
    stage = 'player'
    try:
        # Metadata, range and attachment requests can arrive at once. Wait
        # for this file's opener before reserving another browser slot.
        lock = _opening.setdefault(url, asyncio.Lock())
        async with asyncio.timeout(22), lock:
            cached = _sources.get(url)
            if cached and cached[0] > time.monotonic() and cached[1] != expired:
                return cached[1]
            async with _slots:
                source = await _source(url)
            stage = 'file'
            target = await _video_url(url, match[1], source)
            _sources[url] = time.monotonic() + 90, target
            _sources.move_to_end(url)
            if len(_sources) > 32:
                _sources.popitem(last=False)
            return target
    except Exception as exc:
        # Never log the temporary media URL or the player's request parameters.
        _log.warning('Streamtape %s failed (%s)', stage, type(exc).__name__)
        raise

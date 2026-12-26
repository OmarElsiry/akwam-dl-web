"""Read a FaselHD-listed Streamtape player's own MP4 response."""
import asyncio
import re
from urllib.parse import parse_qs, urlsplit

import httpx

from .media_files import check_public_request
from .public_catalogue import CatalogueUnavailable
from .serverless_browser import launch_options


EMBED = re.compile(r'https://streamtape\.cc/e/([A-Za-z0-9_-]{8,32})/?')
_CDN = re.compile(r'[0-9]{1,20}\.tapecontent\.net')


def _media_response(response, file_id):
    """Only accept a media request for this file redirected by the player."""
    if response.status not in (200, 206) or response.request.resource_type != 'media':
        return False
    parts = urlsplit(response.url)
    if (parts.scheme != 'https' or not _CDN.fullmatch(parts.netloc)
            or not parts.path.startswith(f'/radosgw/{file_id}/')
            or response.headers.get('content-type', '').split(';')[0].lower() != 'video/mp4'):
        return False
    previous = response.request.redirected_from
    if not previous:
        return False
    ref = urlsplit(previous.url)
    return (ref.scheme == 'https' and ref.netloc == 'streamtape.cc' and ref.path == '/get_video'
            and parse_qs(ref.query).get('id') == [file_id])


async def media(url):
    match = EMBED.fullmatch(url)
    if not match:
        raise CatalogueUnavailable('Invalid Streamtape player')
    from playwright.async_api import TimeoutError as PlaywrightTimeout, async_playwright

    async def restrict(route):
        parts = urlsplit(route.request.url)
        if parts.scheme == 'https' and (
                parts.netloc in ('streamtape.cc', 'thumb.tapecontent.net') or _CDN.fullmatch(parts.netloc)):
            await route.continue_()
        else:
            await route.abort()

    async with asyncio.timeout(19):
        options = await asyncio.to_thread(launch_options)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(**options, timeout=7000)
            try:
                tab = await browser.new_page(accept_downloads=False, service_workers='block')
                await tab.context.route('**/*', restrict)
                document = await tab.goto(url, wait_until='domcontentloaded', timeout=7000)
                if not document or not document.ok or tab.url != url:
                    raise CatalogueUnavailable('Streamtape player unavailable')
                video = tab.locator('video#mainvideo')
                await video.wait_for(state='visible', timeout=3000)
                async with tab.expect_response(
                        lambda r: _media_response(r, match[1]) and r.frame == tab.main_frame,
                        timeout=8000) as pending:
                    # Click the visible play control over the centre of the video.
                    box = await video.bounding_box()
                    if not box:
                        raise CatalogueUnavailable('Streamtape player unavailable')
                    for _ in range(2):
                        await tab.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                        try:
                            await tab.wait_for_function('document.querySelector("#mainvideo").currentSrc', timeout=1400)
                            break
                        except PlaywrightTimeout:
                            pass
                source = (await pending.value).url
                await check_public_request(httpx.Request('GET', source))
                return source
            finally:
                await browser.close()

import re
import time
from typing import Optional
from urllib.parse import urlparse, urljoin

# Known provider origins, retained for older callers. Only the selected
# title page is used for a given request.
PARTNER_REFERERS = [
    'https://shahied4u.info/',
    'https://w13.royal-drama.com/',
    'https://wecima.tips/',
    'https://faselhd.online/',
    'https://shahidfuryu.day/',
    'https://shhahhid4u.com/',
    'https://e.royal-drama.com/',
    'https://tv10.egydead.live/',
    'https://wecima.cx/',
    'https://sahid4u.com/',
    'https://faselhd.com/',
    'https://egydead.skin/',
    'https://mycima.cx/',
    'https://akwam.ss/',
    'https://faselhd.rip/',
    'https://wecima.show/',
    'https://vidspeed.org/',
    'https://callistanise.com/',
    'https://playmogo.com/',
]

def _is_manifest_url(u: str) -> bool:
    """Heuristic: does this URL look like an HLS master/playlist?"""
    if not u or u.startswith('blob:'):
        return False
    path = urlparse(u).path.lower()
    name = path.rsplit('/', 1)[-1]
    return (
        name.endswith(('.m3u8', '.m3u'))
        or name == 'master.txt'
        or 'playlist' in name
        or 'manifest' in name
        or 'urlset' in name
    )


def _manifest_candidate_score(url: str) -> int:
    """Prefer stable player manifests over signed bootstrap mirrors.

    StreamHG-family players commonly request both a signed ``/hls2/``
    bootstrap playlist and a ``/hls3/.../master.txt`` playlist.  Both master
    responses are valid, but relative variants below the hls2 mirror can be
    forbidden while the hls3 variants are fetchable.  Rank only manifests the
    browser actually requested; this does not invent or transform host URLs.
    """
    low = (url or '').lower()
    score = 0
    if '/hls3/' in low:
        score += 40
    if 'master.txt' in low:
        score += 20
    if '/hls2/' in low:
        score -= 20
    if '?' in url:
        score -= 5
    return score


# Full-file video extensions (exclude HLS segments like .ts/.woff2).
_VIDEO_FILE_EXTS = ('.mp4', '.mkv', '.webm', '.m4v', '.mov')
_FRAGMENT_EXTS = ('.ts', '.m4s', '.m4a', '.aac', '.cmfv', '.cmfa')
_AD_DOMAINS = (
    'doubleclick', 'googlesyndication', 'google-analytics',
    'exoclick', 'popads', 'adsterra', 'propellerads',
)


def _first_video_file(captured) -> Optional[str]:
    """From a set of requested URLs, return the most likely direct video
    file URL (mp4/webm/mkv/...), ignoring ad domains."""
    cands = []
    for u in captured:
        lu = (u or '').lower()
        if urlparse(lu).path.endswith(_VIDEO_FILE_EXTS) and not any(
            d in lu for d in _AD_DOMAINS
        ):
            cands.append(u)
    if not cands:
        return None
    # Prefer the longest URL (real video paths tend to be longer than ads).
    cands.sort(key=len, reverse=True)
    return cands[0]


def _metadata_request(route, files):
    """Record a player file without letting the resolver start streaming it."""
    request = route.request
    url = request.url
    path = urlparse(url).path.lower()
    if path.endswith(_FRAGMENT_EXTS):
        return route.abort()
    if path.endswith(_VIDEO_FILE_EXTS):
        if request.resource_type == 'media' and not any(ad in url.lower() for ad in _AD_DOMAINS):
            files[url] = request.frame.url
        return route.abort()
    return route.continue_()


def capture_hls_manifest(embed_url: str, referer: str = None, cookies: list = None,
                         timeout_ms: int = 20000) -> Optional[tuple]:
    """Observe media loaded by one player, within one total time budget.

    Preserve its final frame URL and cookies together with the media resource.
    A rejected or missing embed is a failure for this server. The user can
    select another server without waiting for unrelated sites to be tried.
    """
    from playwright.sync_api import sync_playwright, Error

    deadline = time.monotonic() + timeout_ms / 1000

    def remaining():
        return max(1, int((deadline - time.monotonic()) * 1000))

    parsed = urlparse(embed_url)
    if parsed.scheme not in ('https', 'http') or not parsed.hostname:
        return None
    watch_page = _host_is_sahid4u(embed_url) and '/watch/' in parsed.path
    manifests, files = {}, {}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                timeout=remaining(), args=['--autoplay-policy=no-user-gesture-required'])
            try:
                context = browser.new_context(
                    accept_downloads=False, service_workers='block',
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                               '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    viewport={'width': 1280, 'height': 720},
                )
                for cookie in cookies or []:
                    if not isinstance(cookie, dict) or not cookie.get('name'):
                        continue
                    domain = cookie.get('domain') or cookie.get('host') or parsed.hostname
                    context.add_cookies([{
                        'name': cookie['name'], 'value': str(cookie.get('value', '')),
                        'domain': domain, 'path': cookie.get('path') or '/',
                        'secure': bool(cookie.get('secure')),
                    }])
                page = context.new_page()
                page.on('popup', lambda popup: popup.close())
                context.route('**/*', lambda route: _metadata_request(route, files))

                def observe(response):
                    if response.status not in (200, 206):
                        return
                    url = response.url
                    if any(d in url.lower() for d in _AD_DOMAINS):
                        return
                    try:
                        kind = response.headers.get('content-type', '').lower()
                        if 'html' in kind or 'json' in kind:
                            return
                        source = response.frame.url
                        if not source.startswith(('http://', 'https://')):
                            source = page.url
                        if 'mpegurl' in kind or _is_manifest_url(url):
                            manifests[url] = (response, source)
                        elif (response.request.resource_type == 'media'
                              and (kind.startswith(('video/mp4', 'video/webm', 'video/x-matroska'))
                                   or urlparse(url).path.lower().endswith(_VIDEO_FILE_EXTS))):
                            files[url] = source
                    except (ValueError, Error):
                        # Service workers and detached frames may have no URL.
                        return

                page.on('response', observe)
                response = page.goto(embed_url, referer=referer or None,
                                     wait_until='domcontentloaded', timeout=remaining())
                if not response or response.status >= 400:
                    return None
                if watch_page:
                    page.locator('[data-server-key]').first.click(timeout=min(7000, remaining()))
                else:
                    play = page.locator(
                        '.vjs-big-play-button, .jw-display-icon-container, button[aria-label="Play"]'
                    ).first
                    if play.is_visible():
                        try:
                            play.click(timeout=min(1500, remaining()))
                        except Error:
                            pass
                first_seen = None
                while remaining() > 1:
                    if manifests or files:
                        if first_seen is None:
                            first_seen = time.monotonic()
                        if time.monotonic() - first_seen >= .75 or remaining() < 250:
                            for url in sorted(list(manifests), key=_manifest_candidate_score, reverse=True):
                                playlist, source = manifests.pop(url)
                                try:
                                    body = playlist.body().decode('utf-8-sig', errors='replace').lstrip()
                                except Error:
                                    continue
                                if body.startswith('#EXTM3U'):
                                    return url, body, source, context.cookies()
                            if files:
                                target = _first_video_file(files) or next(iter(files))
                                return target, None, files[target], context.cookies()
                    if first_seen is None:
                        for frame in page.frames:
                            try:
                                frame.evaluate("""() => {
                                    for (const video of document.querySelectorAll('video')) {
                                        if (video.paused) video.play().catch(() => {});
                                    }
                                }""")
                            except Error:
                                pass
                    page.wait_for_timeout(min(250, remaining()))
            finally:
                browser.close()
    except Error:
        return None
    return None


_SAHID4U_HOSTS = ('shahie4u.co', 'shhahhid4u.com', 'sahid4u.com', 'shaaheid4u.',
                  'shahid4u.', 'shahied4u.', 'shahidfuryu.', 'sahid4u.')


def _host_is_sahid4u(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(d in host for d in _SAHID4U_HOSTS)


def capture_sahid4u_watch(watch_url: str, timeout_ms: int = 20000) -> Optional[tuple]:
    """Compatibility wrapper for clients expecting a URL and player origin."""
    result = capture_hls_manifest(watch_url, timeout_ms=timeout_ms)
    return (result[0], result[2]) if result else None


def resolve_embed_via_browser(embed_url: str, referer: str = None, cookies: list = None,
                               timeout_ms: int = 15000) -> Optional[str]:
    """
    Open an embed video page in a headless Chromium browser and capture
    the actual video URL (m3u8/mp4) that loads via JavaScript.

    Returns the first captured m3u8/mp4 URL, or None if nothing found.
    """
    result = capture_hls_manifest(embed_url, referer=referer, cookies=cookies,
                                  timeout_ms=timeout_ms)
    if isinstance(result, tuple):
        return result[0]
    return result


async def get_mp4_via_browser(url: str) -> str:
    """
    Physically opens the Akwam download page in a headless browser,
    waits for the countdown, and forcefully clicks the download button
    to bypass ad overlays and capture the final .mp4 link.
    """
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 720}
            )
            page = await context.new_page()

            mp4_url = None

            def handle_request(req):
                nonlocal mp4_url
                if ".mp4" in req.url and "thumb" not in req.url:
                    mp4_url = req.url
            page.on("request", handle_request)

            async def handle_popup(popup):
                nonlocal mp4_url
                if ".mp4" in popup.url:
                    mp4_url = popup.url
            page.on("popup", handle_popup)

            await page.goto(url, wait_until="domcontentloaded")
            
            # Wait for button
            try:
                await page.wait_for_selector('a.download, a:has-text("تحميل")', timeout=10000)
                btn = await page.query_selector('a.download, a:has-text("تحميل")')
                if btn:
                    # Double click to bypass transparent ad overlay
                    try:
                        await btn.click(force=True)
                        await page.wait_for_timeout(500)
                        await btn.click(force=True)
                    except Exception:
                        pass
                    
                    # Wait for capture
                    for _ in range(10):
                        if mp4_url:
                            break
                        await page.wait_for_timeout(500)
                        
                        href = await btn.get_attribute('href')
                        if href and '.mp4' in href:
                            mp4_url = href
                            break
            except Exception:
                pass

            await browser.close()
            return mp4_url
    except Exception as e:
        print(f"Browser extraction failed for {url}: {e}")
        return None

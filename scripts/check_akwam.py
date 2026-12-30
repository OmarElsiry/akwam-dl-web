"""Opt-in live release check. Read a small sample of each selected file, then close the player."""
import argparse
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from playwright.sync_api import sync_playwright

if __package__:
    from .playback_cli import parse_playback_args
else:
    from playback_cli import parse_playback_args


def check_file(client, url, size):
    for start, end in ((0, 65535), (size - 8192, size - 1)):
        with client.stream('GET', url, headers={'Range': f'bytes={start}-{end}'}) as response:
            if (response.status_code != 206
                    or response.headers.get('content-range') != f'bytes {start}-{end}/{size}'
                    or not response.headers.get('content-disposition', '').startswith('attachment;')):
                raise ValueError('Invalid attachment or file size')
            length = end - start + 1
            block = next(response.iter_bytes(length), b'')
            if len(block) != length:
                raise ValueError('Incomplete file range')
            if not start and not (block[4:8] == b'ftyp' or block.startswith(b'\x1aE\xdf\xa3')):
                raise ValueError('Invalid video header')


def play(page, client, movie, quality, seek, result):
    """Only pass a native Akwam file whose clock and presented frames advance after a seek."""
    sizes = {}

    def capture(response):
        request = response.request
        if request.resource_type != 'media' or response.status not in (200, 206):
            return
        while request.redirected_from:
            request = request.redirected_from
        size = (response.headers.get('content-range', '').rsplit('/', 1)[-1] if response.status == 206
                else response.headers.get('content-length', ''))
        if size.isdigit():
            sizes.setdefault(request.url, set()).add(int(size))

    page.on('response', capture)
    try:
        result['stage'] = 'play'
        start = time.monotonic()
        page.get_by_role('button', name=re.compile('^Play ' + re.escape(quality) + r'(?: ·|$)')).first.click()
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return v && v.videoWidth && v.currentTime > .5 && !v.paused;
        }""", timeout=120000)
        video = page.locator('video')
        result['start_seconds'] = round(time.monotonic() - start, 2)
        result['dimensions'] = video.evaluate('v => [v.videoWidth, v.videoHeight]')
        result['stage'] = 'seek'
        start = time.monotonic()
        video.evaluate("""(v, t) => {
            if (v.duration <= t + 2) throw Error('Seek target outside movie');
            v.currentTime = t;
        }""", seek)
        page.wait_for_function("""t => {
            const v = document.querySelector('video');
            return v && !v.seeking && !v.paused && v.readyState >= 2 && v.currentTime > t;
        }""", arg=seek, timeout=90000)
        result['seek_seconds'] = round(time.monotonic() - start, 2)
        frames = """v => {
            const q = v.getVideoPlaybackQuality();
            return q.totalVideoFrames - q.droppedVideoFrames;
        }"""
        before = video.evaluate(frames)
        page.wait_for_function("""t => {
            const v = document.querySelector('video');
            return v && !v.paused && !v.seeking && v.currentTime > t + 1.5;
        }""", arg=seek, timeout=30000)
        result['presented_after_seek'] = video.evaluate(frames) - before
        source, url, delivery = video.evaluate("""v => [v.currentSrc,
            new URL(v.closest('.embed-frame-wrap')._filePath, location.origin).href, v.dataset.delivery]""")
        if result['presented_after_seek'] < 3 or not sizes.get(source):
            raise ValueError('No frames or no Akwam media responses')
        result['stage'] = 'source'
        if (urlsplit(url).netloc != urlsplit(page.url).netloc or urlsplit(url).path != '/api/akwam-stream'
                or delivery not in ('direct', 'fallback') or (delivery == 'fallback') != (source == url)):
            raise ValueError('Wrong playback source')
        result['delivery'] = delivery
        query = parse_qs(urlsplit(url).query)
        if query.get('quality', ['Original'])[0] != quality:
            raise ValueError('Wrong resolution')
        if len(sizes[source]) != 1:
            raise ValueError('Media changed during playback')
        size = next(iter(sizes[source]))
        result['bytes'] = size
        page.keyboard.press('Escape')
        result['stage'] = 'attachment'
        download = httpx.URL(url).copy_set_param('download', movie + ' - ' + quality)
        check_file(client, download, size)
        result['stage'] = 'passed'
    finally:
        page.remove_listener('response', capture)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site', help='Root URL of the deployment to check')
    parser.add_argument('--movie', action='append', help='Exact catalogue title. Repeat to select several.')
    parser.add_argument('--quality', help='Check just this quality, e.g. 720p. Default checks every edition.')
    parser.add_argument('--seek', type=int, default=85)
    parser.add_argument('--width', type=int, default=1280)
    args = parse_playback_args(parser)
    if args.seek < 1:
        parser.error('Choose a positive seek time')
    failed = 0
    with sync_playwright() as pw, httpx.Client(timeout=50) as client:
        browser = pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required', '--mute-audio'])
        page = browser.new_page(viewport={'width': args.width, 'height': 840})
        # Exercise the stable outage catalogue of 22 releases even as the
        # homepage changes. Quality, playback and attachment calls remain live.
        page.route('**/api/discover/*', lambda route: route.fulfill(status=503, json={}))
        page.goto(args.site, wait_until='domcontentloaded')
        names = page.evaluate("allPicks.filter(i=>i.source==='akwam' && i.type==='movie').map(i=>i.name)")
        if not names or (args.movie and set(args.movie) - set(names)):
            parser.error('Missing movie or empty catalogue')
        for movie in args.movie or names:
            card = page.locator('#discover .pick').and_(page.get_by_title(movie, exact=True)).first
            controls = page.locator('.quality-play .quality-tag')
            try:
                card.click()
                controls.first.wait_for()
                labels = controls.all_text_contents()
                if args.quality and args.quality not in labels:
                    raise ValueError('Requested edition missing')
            except Exception as exc:
                print(json.dumps(dict(movie=movie, stage='listing', error=type(exc).__name__)), flush=True)
                page.keyboard.press('Escape')
                failed += 1
                continue
            for number, quality in enumerate([args.quality] if args.quality else labels):
                result = dict(movie=movie, quality=quality, stage='listing', seek_target=args.seek)
                try:
                    if number:
                        card.click()
                    play(page, client, movie, quality, args.seek, result)
                except Exception as exc:
                    # Keep signed links, upstream identifiers and cookies out of reports.
                    result['error'] = type(exc).__name__
                    failed += 1
                    page.keyboard.press('Escape')
                print(json.dumps(result, ensure_ascii=False), flush=True)
        browser.close()
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())

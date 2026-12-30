"""Exercise six provider parsers and the real API/UI using generated media.

Requires ffmpeg with libx264, ffprobe, and Playwright Chromium. Network fixtures
replace only provider requests, including the file CDN. No external sites are used.
"""
import json
import re
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
import requests
import uvicorn
from playwright.sync_api import expect, sync_playwright

from api import index

MOVIE = 'https://cdn.example/film.mp4?token=a%26b'
PLAYLIST = 'https://cdn.example/stream/master.m3u8'
FMP4 = 'https://cdn.example/redirected/fragmented.m3u8'
MIRROR = 'https://files.example/download/movie'
DOWNLOAD = f'<a class="download" href="{MIRROR}">720p</a>'
PROVIDERS = ('akwam', 'egydead', 'sahid4u', 'faselhd', 'wecima', 'royaldrama')


def make_video(root):
    def encode(*args):
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', *args], cwd=root, check=True)

    encode('-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=24',
           '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100',
           '-t', '5', '-c:v', 'libx264', '-g', '24', '-pix_fmt', 'yuv420p',
           '-c:a', 'aac', '-movflags', '+faststart', 'film.mp4')
    encode('-i', 'film.mp4', '-c', 'copy', '-f', 'hls', '-hls_time', '1',
           '-hls_list_size', '0', '-hls_playlist_type', 'vod', 'stream.m3u8')
    encode('-i', 'film.mp4', '-c', 'copy', '-f', 'hls', '-hls_time', '1',
           '-hls_segment_type', 'fmp4', '-hls_flags', 'single_file',
           '-hls_playlist_type', 'vod', 'fragmented.m3u8')
    (root / 'master.m3u8').write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=600000\nstream.m3u8\n')


def response(url, markup, status=200):
    result = requests.Response()
    result.url = url
    result.status_code = status
    result._content = markup.encode() if isinstance(markup, str) else markup
    result._content_consumed = True
    result.encoding = 'utf-8'
    return result


def ranged(blob, range_header):
    headers = {'content-type': 'video/mp4', 'accept-ranges': 'bytes'}
    if not range_header:
        return 200, headers, blob
    match = re.fullmatch(r'bytes=(\d+)-(\d*)', range_header)
    start = int(match[1])
    end = min(int(match[2] or len(blob) - 1), len(blob) - 1)
    headers['content-range'] = f'bytes {start}-{end}/{len(blob)}'
    return 206, headers, blob[start:end + 1]


@contextmanager
def upstream_fixtures(root):
    file = (root / 'film.mp4').read_bytes()
    real_client = httpx.AsyncClient
    requested = []

    def cdn(request):
        if str(request.url) == 'https://moon.goldenkite.top/vd/fixture/720.m3u8':
            text = (root / 'fragmented.m3u8').read_text().replace(
                'fragmented.m4s', 'https://cdn.example/redirected/fragmented.m4s')
            return httpx.Response(200, text=text)
        assert request.url.host == 'cdn.example', request.url
        requested.append(request.url.path)
        name = Path(request.url.path).name
        if name == 'film.mp4':
            assert request.url.query == b'token=a%26b'
            code, headers, body = ranged(file, request.headers.get('range'))
            return httpx.Response(code, headers=headers, content=body)
        if name == 'error.mp4':
            return httpx.Response(200, text='<html>Sign in</html>')
        if name == 'master.m3u8' and request.url.path.startswith('/stream/'):
            return httpx.Response(302, headers={'location': '/redirected/master.m3u8'})
        assert request.url.path.startswith('/redirected/'), request.url
        if name.endswith(('.m4s', '.mp4')):
            code, headers, body = ranged((root / name).read_bytes(), request.headers.get('range'))
            return httpx.Response(code, headers=headers, content=body)
        mime = 'application/vnd.apple.mpegurl' if name.endswith('.m3u8') else 'video/mp2t'
        return httpx.Response(200, headers={'content-type': mime}, content=(root / name).read_bytes())

    def client(**kwargs):
        kwargs.pop('event_hooks', None)  # This transport has no real DNS or sockets.
        return real_client(transport=httpx.MockTransport(cdn), **kwargs)

    def akwam(url, **kwargs):
        path = urlsplit(url).path
        if path == '/search':
            body = '<a href="/movie/7/fixture">Fixture</a>'
        elif path.startswith('/movie/'):
            body = """<a class="selected" href="#tab-4">720p</a>
                <div id="tab-4" class="quality tab-content">
                <a class="link-show" href="/watch/7/fixture">Play</a>
                <a class="link-download" href="/download/7/fixture">Download</a></div>"""
        elif path.startswith('/download/'):
            body = '<a download href="https://s1.dl365s.com/film.mp4?x=2&amp;y=3">File</a>'
        else:
            raise AssertionError(url)
        return response(url, body)

    def session_get(session, url, **kwargs):
        if urlsplit(url).hostname == 's1.dl365s.com':
            assert url.endswith('?x=2&y=3')
            requested.append('/akwam-stream')
            if kwargs['headers'].get('Range'):
                requested.append('range-' + kwargs['headers']['Range'])
            code, headers, body = ranged(file, kwargs['headers'].get('Range'))
            result = response(url, body, code)
            result.headers.update(headers)
            result.headers['content-length'] = str(len(body))
            return result
        return akwam(url, **kwargs)

    def sahid(url, **kwargs):
        if '/watch/' in url:
            return 'let rawServers = ' + json.dumps([{'name': 'MP4', 'url': MOVIE}]) + ';'
        if '/download/' in url:
            return '<a class="btn-gray" href="/quality/720">720p</a>'
        return '<a href="/watch/fixture">Watch</a><a href="/download/fixture">Download</a>'

    def royal(url, *, data=None):
        if '/ajax-search.php' in url:
            assert data == {'queryString': 'Fixture'}
            return '<li data-video-id="42"><a href="/watch.php?vid=42">Fixture</a></li>'
        if '/search.php' in url or '/home' in url:
            return '<li class="col-md-3"><a href="/watch.php?vid=42" title="Fixture"></a></li>'
        if '/view.php' in url:
            return f'<li data-embed="{FMP4}"><strong>HLS</strong></li>'
        return '<meta property="og:title" content="Fixture">' + DOWNLOAD

    def fasel(url, **kwargs):
        post = {'id': 42, 'title': {'rendered': 'Fixture'}, 'slug': 'fixture',
                'link': 'https://faselhd.rip/fixture', 'content': {'rendered': DOWNLOAD}}
        if '/wp-json/' in url:
            return response(url, json.dumps([post] if 'search=' in url else post))
        return response(url, '<script>var POST_ID = 43;</script>')

    def ajax(url, data, **kwargs):
        assert data['post_id'] == '43'
        return response(url, json.dumps({'success': data['server'] == '0',
                                         'iframe': f'<iframe src="{PLAYLIST}"></iframe>'}))

    egy_search = '''<li class="movieItem"><a href="https://egydead.skin/fixture/" title="Fixture">
        <img src="https://cdn.example/poster.jpg"><h1>Fixture</h1></a></li>'''
    egy_watch = f'''<ul class="serversList">
        <li data-link="https://cdn.example/error.mp4"><p>Offline</p></li>
        <li data-link="{MOVIE}"><p>MP4</p></li></ul>
        <ul class="download-servers-list"><li><span class="ser-name">Mirror</span>
        <span class="quality">720p</span><a href="{MIRROR}">File</a></li></ul>'''
    wecima = f'''<btn data-url="{MOVIE}" class="activable hoverable" data-xpage="1">
        <strong>MP4</strong></btn><li data-href="{MIRROR}" class="openLinkDown download-item">
        <span class="resolution">720p</span></li>'''
    with ExitStack() as stack:
        # The fixture's off-site landing page is not a file. Avoid real network
        # access even when a downloader tries it as an alternate source.
        resolve_file = index._file_source

        async def fixture_file(target, page):
            if target == MIRROR:
                raise index.HTTPException(502, 'Unavailable mirror')
            assert urlsplit(target).hostname == 'cdn.example', target
            return await resolve_file(target, page)

        stack.enter_context(patch.object(index, '_file_source', fixture_file))
        # Exercise range continuation and seek across boundaries in a tiny file.
        stack.enter_context(patch('api.index.PLAYBACK_WINDOW', 65536))
        for key, function in [
            ('httpx.AsyncClient', client),
            # Force the public catalogue fallback so these fixtures continue
            # to exercise saved URLs and the original provider parsers offline.
            ('httpx.get', lambda *args, **kwargs: httpx.Response(503)),
            ('requests.Session.get', session_get),
            ('api.akwam_api.safe_get', akwam),
            ('api.faselhd_api.safe_get', fasel),
            ('api.faselhd_api.safe_post', ajax),
            ('api.royaldrama_api._fetch', royal),
            ('api.sahid4u_api._fetch', sahid),
            ('curl_cffi.requests.get', lambda url, **kw: response(url, '<a href="/film/fixture"><h3>Fixture</h3></a>')),
            ('api.wecima_api._post_form', lambda *_: json.dumps({'results': [{'slug': 'fixture', 'title': 'Fixture', 'istv': '0'}]})),
            ('api.wecima_api._fetch', lambda *_: wecima),
        ]:
            stack.enter_context(patch(key, function))
        stack.enter_context(patch.dict('os.environ', {'FIRECRAWL_API_KEY': ''}))
        def egy_page(url, **kwargs):
            if '/fixture/' in url:
                return url, '<div class="watchNow"><form method="post"></form></div>'
            return url, egy_search

        stack.enter_context(patch.object(index.egydead, '_fetch', side_effect=egy_page))
        stack.enter_context(patch.object(index.egydead, '_fetch_watch_page',
                                         side_effect=lambda url, data: (url, egy_watch)))
        stack.enter_context(patch.object(index.egydead, '_get_firecrawl', return_value=None))
        stack.enter_context(patch.object(index.egydead, '_cache', {}))
        stack.enter_context(patch.object(index.egydead, '_watch_cache', {}))
        yield requested


@contextmanager
def serve():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(index.app, log_level='error', ws='none'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline
                time.sleep(.01)
            yield f'http://127.0.0.1:{sock.getsockname()[1]}'
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def verify_saved(path):
    probe = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                     'stream=codec_type:format=duration', '-of', 'json', str(path)])
    meta = json.loads(probe)
    assert float(meta['format']['duration']) > 4.8, meta
    assert {stream['codec_type'] for stream in meta['streams']} >= {'video', 'audio'}
    subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'], check=True)


def verify_fasel_player(page, origin, kind):
    """Fail the direct HLS connection and exercise both paths for the relay master."""
    film = kind == 'movie'
    published = 'https://www.faselhd.si/' + ('watch/example-123/' if film else 'series/example-123/season-2/episode-6/')
    source = index.faselhd_si.Source(
        'https://moon.goldenkite.top/vd/fixture/master.m3u8',
        '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=1280x720\n720.m3u8\n',
        'https://vidcore.to/' + ('movie/123' if film else 'tv/123/2/6') + '?sub=ar&theme=FF6A3D')

    def render():
        page.evaluate("""([published, type]) => {
            openModal('Fixture');
            renderWatchPanel('faselhd', {url:'https://faselhd.online/fixture/', type}, {
                type, title:'Fixture', year:'2024', server_status:'available',
                servers:[{name:'FaselHD · VidCore', embed_url:published}]
            });
        }""", [published, kind])

    requests = []

    def track(request):
        url = urlsplit(request.url)
        requests.append(url.path)
        if url.path == '/api/faselhd/playlist':
            requests.append('master' if 'height=0' in url.query else 'edition')
        if requests[-1] == '/api/resolve-embed':
            assert request.post_data_json == {'url': published, 'referer': 'https://faselhd.online/fixture/',
                                              'direct_first': True}

    page.goto(origin)
    page.on('request', track)
    try:
        with patch.object(index.faselhd_si, 'playlist', return_value=source):
            for cached in (True, False):
                requests.clear()
                with ExitStack() as stack:
                    if not cached:
                        stack.enter_context(patch.object(index, '_fasel_preload', return_value={}))
                    render()
                    page.wait_for_function("""() => {
                        const v = document.querySelector('video.player-direct-video');
                        return v && v.videoWidth === 320 && !v.paused && v.currentTime > .15;
                    }""")
                    page.locator('video.player-direct-video').evaluate('v => v.currentTime = 3')
                    page.wait_for_function("""() => {
                        const v = document.querySelector('video.player-direct-video');
                        return !v.seeking && !v.paused && v.currentTime > 3.1;
                    }""")
                    assert ('master' in requests) == (not cached)
                    assert requests.count('edition') == 1
                    assert requests.index('/vd/fixture/master.m3u8') < requests.index('edition')
                    assert '/api/hls-seg' in requests and '/api/faselhd/alternate' not in requests
                    page.keyboard.press('Escape')
            if film:
                # Hold a later fragment until there is a real playback position,
                # then expire it. The next request must reopen the same movie.
                requests.clear()
                pending = []

                def expire(route):
                    if requests.count('/api/hls-seg') == 5:
                        pending.append(route)
                    else:
                        route.continue_()

                page.route('**/api/hls-seg?*', expire)
                try:
                    render()
                    page.wait_for_function("""() => {
                        const v = document.querySelector('video.player-direct-video');
                        return v && !v.paused && v.currentTime > 1.2;
                    }""")
                    assert len(pending) == 1
                    page.locator('video.player-direct-video').evaluate("v => v.dataset.original = 'true'")
                    pending.pop().fulfill(status=403, body='Expired')
                    page.wait_for_function("""() => {
                        const v = document.querySelector('video.player-direct-video');
                        return v && !v.dataset.original && !v.paused && v.videoWidth === 320 && v.currentTime > 1.5;
                    }""")
                    assert page.locator('.embed-frame-wrap').evaluate('w => w._resumeAt') >= 1.2
                    assert requests.count('/api/resolve-embed') == 2
                    assert '/api/faselhd/alternate' not in requests
                    page.keyboard.press('Escape')
                finally:
                    page.unroute('**/api/hls-seg?*', expire)
    finally:
        page.remove_listener('request', track)
    print('FaselHD', kind, 'preloading, standard playlists and seeking OK')


def verify_featured_playback(page, origin, requested):
    """Play video through the homepage, then resume on the manual MP4 choice."""
    movie = {'name': 'Dune Part Two', 'year': '2024', 'type': 'movie',
             'url': 'https://egydead.ca/titles/1303/dune-part-two'}
    watch = {'title': movie['name'], 'servers': [
        {'name': 'Video', 'url': 'https://egybestvid.com/embed-fixture.html'}]}
    page.goto(origin)
    page.evaluate("Object.defineProperty(navigator, 'connection', {value: {effectiveType: '3g'}})")
    page.locator('.steps [title="Dune: Part Two"]').click()
    start = len(requested)
    with patch.object(index.egydead_index, 'search', return_value=[movie]), \
            patch.object(index.egydead_index, 'watch', return_value=watch), \
            patch.object(index.egydead_ca, 'public_playlist', return_value=PLAYLIST):
        page.get_by_role('button', name='Watch now').click()
        expect(page.locator('#modalTitle')).to_have_text('Dune: Part Two · EgyDead')
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return v && v.videoWidth === 320 && v.currentTime > .15 && !v.paused;
        }""")
        page.locator('video').evaluate('(v) => {v.currentTime = 2}')
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return v.currentTime > 2.1 && !v.seeking && !v.paused;
        }""")
        assert '/redirected/stream.m3u8' in requested[start:]
        assert '/akwam-stream' not in requested[start:]
        page.get_by_role('button', name='Change quality').click()
        expect(page.locator('.panel-label')).to_contain_text('Resume at 0:02')
        expect(page.locator('#modalList button').first).to_contain_text('Stream on EgyDead')
        page.get_by_text('720p', exact=True).click()
        expect(page.locator('#modalTitle')).to_have_text('Dune: Part Two · 720p')
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return v && v.videoWidth && v.currentTime > 2.2 && !v.seeking && !v.paused;
        }""", timeout=1900)
        assert '/akwam-stream' in requested[start:]
        page.keyboard.press('Escape')
        print('Featured movie, HLS playback, seeking and resume on Akwam OK', flush=True)


def verify_akwam_recovery(page):
    attempts = []

    def unavailable(route):
        attempts.append(route.request.url)
        route.fulfill(status=502, content_type='application/json', body='{}')

    pattern = '**/api/akwam-stream?*'
    page.route(pattern, unavailable)
    try:
        def select_movie():
            page.get_by_role('button', name='Open Dune: Part Two 2024').first.click()
            page.locator('.quality-play').filter(has_text='720p').first.click()
            expect(page.locator('.player-resolve-status')).to_have_text('Reconnecting to Akwam…')

        select_movie()
        expect(page.get_by_role('button', name='Retry direct')).to_be_visible()
        assert len(attempts) == 2 and attempts[0] == attempts[1]
        page.keyboard.press('Escape')
        select_movie()
        page.keyboard.press('Escape')
        page.wait_for_timeout(950)
        assert len(attempts) == 3
        expect(page.locator('#overlay')).to_be_hidden()
        print('Akwam retries only once and cancels on close OK', flush=True)
    finally:
        page.unroute(pattern, unavailable)


def verify_akwam_download(page, path):
    """Exercise a dropped request and a same-sized replacement behind the real UI."""
    button = page.get_by_role('button', name='Download 720p', exact=True)
    get_video = index.akwam.stream_video
    first = 'bytes=0-65535'
    rest = f'bytes=65536-{path.stat().st_size - 1}'
    attempts = []

    def upstream(url, requested, *args):
        attempts.append(requested)
        if not changed and len(attempts) == 2:
            return None, None
        response, info = get_video(url, requested, *args)
        info['etag'] = '"changed"' if changed and len(attempts) > 1 else '"original"'
        return response, info

    for changed in (False, True):
        attempts.clear()
        with patch.object(index.akwam, 'stream_video', side_effect=upstream):
            with page.expect_download() as event:
                button.click()
            download = event.value
            if changed:
                assert download.failure(), 'A changed version must never be appended'
                assert attempts == [first, rest], attempts
            else:
                assert download.failure() is None
                assert attempts == [first, rest, rest], attempts
                assert download.path().read_bytes() == path.read_bytes()
                verify_saved(download.path())
    print('Interrupted Akwam download recovered and changed file rejected', flush=True)


def verify_direct_editions(page):
    """A stale file must never become a quality option or restart playback."""
    pattern = '**/api/download-options/sahid4u'
    calls = []

    def available(route):
        calls.append(route.request.url)
        route.fulfill(json={'qualities': [
            {'quality': q, 'url': f'/api/download/title/sahid4u?host=cdn.example&quality={q}'}
            for q in ('720p', '480p')
        ]})

    page.route(pattern, available)
    try:
        page.set_viewport_size({'width': 320, 'height': 780})
        page.evaluate("""url => {
            openModal('Editions');
            renderWatchPanel('sahid4u', {url:'https://shahid4u.fans/film-example/', name:'Editions'}, {
                direct_urls:['720p', '1080p', '480p'].map(quality =>
                    ({name:'Direct ' + quality, url:url + '#' + quality, quality})),
                servers:[{name:'Mirror', url:'https://other.example/embed'}]
            });
        }""", MOVIE)
        quality = page.locator('.server-editions .playback-picker select')
        page.wait_for_function("() => document.querySelector('video')?.currentTime > 0.1")
        assert not calls, 'Opening the player must not probe other files through the server'
        panel = page.locator('.downloads-section summary')
        expect(panel).to_contain_text('Quality')
        panel.click()
        expect(quality.locator('option')).to_have_text(['720p', '480p'])
        panel.click()
        expect(page.locator('#videoServer option')).to_have_text(['Direct', 'Mirror'])
        video = page.locator('video.player-direct-video')
        video.evaluate("v => { v.pause(); v.currentTime = 2; v.dataset.start = 'same'; }")
        page.wait_for_function("() => !document.querySelector('video').seeking")
        expect(quality).to_have_value('480p')
        quality.select_option('480p')
        expect(video).to_have_attribute('data-start', 'same')
        quality.select_option('720p')
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return v && !v.dataset.start && !v.paused && !v.seeking && v.currentTime > 0.05;
        }""")
        assert video.evaluate('v => v.currentTime') >= 2
        assert 'quality=720p' in page.locator('.embed-frame-wrap').evaluate('e=>e._titleDownload')
        assert page.locator('#mainModal').evaluate('(m) => m.scrollWidth <= m.clientWidth + 1')
        page.locator('#videoServer').select_option(label='Mirror')
        expect(quality).to_be_hidden()
        page.locator('#videoServer').select_option(label='Direct')
        expect(quality).to_have_value('720p')
        page.locator('.downloads-section summary').click()
        expect(page.locator('.downloads-section .quality-option')).to_have_count(2)
        assert len(calls) == 1
        print('Verified file choices, server switching and resume OK', flush=True)
    finally:
        page.keyboard.press('Escape')
        page.unroute(pattern, available)


def run():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        make_video(root)
        with upstream_fixtures(root) as requested, serve() as origin:
            browser = pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
            page = browser.new_page(accept_downloads=True)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
            page.route('https://cdn.example/poster.jpg', lambda route:
                       route.fulfill(path=Path(__file__).parent / 'artwork/tt15239678-poster.jpg'))
            page.set_default_timeout(8000)
            page.goto(origin)
            for i, provider in enumerate(PROVIDERS):
                page.set_viewport_size({'width': 390 if i % 2 else 1280, 'height': 780})
                page.locator('#sourceToggle').click()
                page.locator(f'.provider-opt[data-value="{provider}"]').click()
                page.locator('#searchInput').fill('Fixture')
                page.locator('#searchBtn').click()
                if provider == 'egydead':
                    # Only the browser has access to the image fixture.
                    page.wait_for_function("""() => document.querySelector('#resultsGrid img')?.naturalWidth > 0""")
                    assert '/poster.jpg' not in requested
                    assert page.locator('#resultsGrid img').first.get_attribute('src') == 'https://cdn.example/poster.jpg'
                page.locator('.result-item').first.click()
                if provider == 'akwam':
                    page.get_by_text('720p', exact=True).first.click()
                expect(page.get_by_role('button', name='Download video')).to_be_visible()
                expect(page.locator('.downloads-section a')).to_have_count(0)
                page.wait_for_function("""() => {
                    const v = document.querySelector('video');
                    return v && v.videoWidth === 320 && v.currentTime > .15 && !v.paused;
                }""")
                if provider == 'egydead':
                    expect(page.get_by_role('button', name='MP4', exact=True)).to_have_attribute('aria-pressed', 'true')
                    assert '/error.mp4' in requested, 'Both failed direct URLs must retain their original relay order'
                page.locator('video').evaluate('(v) => {v.currentTime = 3}')
                page.wait_for_function("""() => {
                    const v = document.querySelector('video');
                    return v && v.currentTime > 3.1 && !v.seeking;
                }""")
                if provider == 'akwam':
                    page.get_by_role('button', name='Change quality').click()
                    expect(page.locator('.panel-label')).to_contain_text('Resume at 0:0')
                    # A cold serverless request can fail after listing a valid
                    # file. Reopen the same rendition once, at the saved time.
                    failures = []

                    def unavailable(route):
                        failures.append(route.request.url)
                        route.fulfill(status=502, content_type='application/json', body='{}')

                    page.route('**/api/akwam-stream?*', unavailable, times=1)
                    page.get_by_text('720p', exact=True).first.click()
                    page.wait_for_function("""() => {
                        const v = document.querySelector('video');
                        return v && v.videoWidth && v.currentTime > 3 && !v.paused && !v.seeking;
                    }""", timeout=4800)
                    assert failures == [page.locator('video').evaluate('v => v.currentSrc')]
                assert page.locator('#mainModal').evaluate('(m) => m.scrollWidth <= m.clientWidth + 1')
                if provider == 'egydead':
                    # A single click must survive a different worker handling the
                    # download, while the original player stays in place.
                    index.SESSION_STORE.clear()
                with page.expect_download() as pending:
                    page.get_by_role('button', name='Download video').click()
                download = pending.value
                expect(page.locator('video')).to_be_visible()
                assert download.failure() is None
                path = root / (provider + '-' + download.suggested_filename)
                download.save_as(path)
                verify_saved(path)
                if provider not in ('royaldrama', 'faselhd'):
                    assert path.read_bytes() == (root / 'film.mp4').read_bytes()
                if provider != 'akwam':
                    with page.expect_response('**/api/download-options/' + provider) as checked:
                        page.locator('.downloads-section summary').click()
                    options = checked.value.json()
                    assert checked.value.ok and options['qualities'], (provider, options)
                    assert all(file['url'].startswith('/api/download/title/' + provider + '?')
                               and 'token' not in file['url'] for file in options['qualities'])
                    index.SESSION_STORE.clear()
                    with page.expect_download() as direct:
                        page.locator('.file-save').first.click()
                    assert direct.value.failure() is None
                    via_title = root / ('title-' + provider + '-' + direct.value.suggested_filename)
                    direct.value.save_as(via_title)
                    verify_saved(via_title)
                    assert via_title.read_bytes() == path.read_bytes()
                    assert len(page.context.pages) == 1
                else:
                    page.get_by_role('button', name='Change quality').click()
                    verify_akwam_download(page, path)
                page.keyboard.press('Escape')
                expect(page.locator('#overlay')).to_be_hidden()
                print(provider, 'search, playback, seek and decoded download OK', path.stat().st_size, flush=True)
            assert 'range-bytes=0-65535' in requested, requested
            assert any(re.match(r'range-bytes=[1-9]', entry) for entry in requested), requested
            assert '/akwam-stream' in requested and '/redirected/stream.m3u8' in requested
            assert '/redirected/fragmented.m3u8' in requested
            for kind in ('episode', 'movie'):
                verify_fasel_player(page, origin, kind)
            verify_featured_playback(page, origin, requested)
            verify_akwam_recovery(page)
            verify_direct_editions(page)
            assert not errors, errors
            browser.close()


if __name__ == '__main__':
    run()

"""Play generated MP4 and HLS media from a second origin, without live provider traffic."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

from media_flow_regression_check import (
    FMP4, MOVIE, PLAYLIST, PROVIDERS, index, make_video, ranged, serve, upstream_fixtures,
)

PROXIES = {'/api/akwam-stream', '/api/proxy-stream', '/api/hls-proxy', '/api/hls-seg',
           '/api/media-proxy', '/api/faselhd/playlist'}


class Viewer:
    def __init__(self, browser, root, site):
        self.root = root
        self.site = site
        self.requests, self.errors = [], []
        self.block = set()
        self.page = browser.new_page()
        self.page.set_default_timeout(8500)
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.page.route('**/*', self.route)
        self.page.goto(site)

    def route(self, route):
        request = route.request
        url = urlsplit(request.url)
        path = url.path
        if request.url.startswith(self.site + '/'):
            if path.startswith('/api/discover/'):
                return route.fulfill(status=503, json={})
            if path.startswith('/api/'):
                self.requests.append(path)
            return route.continue_()
        secure = url.hostname == 'mycima-my.com' and url.query == 'secure_stream=test'
        if not secure and url.hostname not in ('cdn.example', 's1.dl365s.com', 'moon.goldenkite.top'):
            return route.abort()
        name = 'film.mp4' if secure else Path(path).name
        if name == 'poster.jpg':
            return route.abort()
        assert 'sid=' not in url.query and 'ref=' not in url.query, path
        assert 'referer' not in request.headers, path
        self.requests.append('cdn/' + name)
        if name in self.block:
            return route.abort()
        if name in ('film.mp4', 'fragmented.m4s'):
            code, headers, body = ranged((self.root / name).read_bytes(), request.headers.get('range'))
            # A plain <video> can play a cross-origin MP4 without a CORS fetch.
            if name.endswith('.m4s'):
                headers['access-control-allow-origin'] = '*'
            return route.fulfill(status=code, headers=headers, body=body)
        if name in ('master.m3u8', 'stream.m3u8', 'fragmented.m3u8') or name.startswith('stream') and name.endswith('.ts'):
            mime = 'video/mp2t' if name.endswith('.ts') else 'application/vnd.apple.mpegurl'
            return route.fulfill(content_type=mime, headers={'access-control-allow-origin': '*'},
                                 body=(self.root / name).read_bytes())
        return route.abort()

    def open(self, source, url, resume=0):
        self.requests.clear()
        self.page.evaluate("""([source, url, resumeAt]) => {
            openModal('Fixture');
            const item = {url:'https://catalogue.example/watch', type:'movie', name:'Fixture'};
            renderWatchPanel(source, item, {servers:[{name:'Test', url}], resumeAt});
        }""", [source, url, resume])

    def playing(self, seconds=.12):
        self.page.wait_for_function("""t => {
            const v = document.querySelector('video.player-direct-video');
            return v && v.videoWidth === 320 && !v.paused && !v.seeking && v.currentTime > t;
        }""", arg=seconds)

    def close_player(self):
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#overlay')).to_be_hidden()
        assert not self.errors, self.errors

    def verify_direct(self):
        self.playing()
        expect(self.page.locator('video')).to_have_attribute('data-delivery', 'direct')
        self.page.locator('video').evaluate('v => v.currentTime = 3')
        self.playing(3.1)
        assert any(x.startswith('cdn/') for x in self.requests), self.requests
        assert not PROXIES.intersection(self.requests), self.requests
        assert not any(x.startswith('/api/download-options/') for x in self.requests)
        self.close_player()


def direct_catalogues(viewer):
    page = viewer.page
    for provider in PROVIDERS:
        page.locator('#sourceToggle').click()
        page.locator(f'.provider-opt[data-value="{provider}"]').click()
        page.locator('#searchInput').fill('Fixture')
        page.locator('#searchBtn').click()
        viewer.requests.clear()
        page.locator('.result-item').first.click()
        if provider == 'akwam':
            page.get_by_text('720p', exact=True).first.click()
        viewer.verify_direct()
        if provider == 'egydead':
            assert viewer.requests.index('cdn/error.mp4') < viewer.requests.index('cdn/film.mp4')
        assert '/api/resolve-embed' not in viewer.requests, viewer.requests
        print(provider, 'direct playback and seeking OK')


def resolved_players(viewer):
    player = 'https://egybestvid.com/embed-fixture.html'
    with patch.object(index.egydead_ca, 'public_playlist', return_value=PLAYLIST):
        viewer.open('egyDead', player)
        viewer.verify_direct()
        assert viewer.requests.count('/api/resolve-embed') == 1
    for path in ('watch/example-123/', 'series/example-123/season-2/episode-6/'):
        source = index.faselhd_si.Source(
            'https://moon.goldenkite.top/vd/fixture/master.m3u8',
            '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=1280x720\n720.m3u8\n',
            'https://vidcore.to/' + ('movie/123' if path.startswith('watch') else 'tv/123/2/6'))
        with patch.object(index.faselhd_si, 'playlist', return_value=source):
            viewer.open('faselhd', 'https://www.faselhd.si/' + path)
            viewer.verify_direct()
            assert viewer.requests.count('/api/resolve-embed') == 1
            assert '/api/faselhd/alternate' not in viewer.requests
    with patch.object(index.streamtape, 'browser_file', return_value=MOVIE) as resolve:
        viewer.open('faselhd', 'https://streamtape.cc/e/fixture123')
        viewer.verify_direct()
        resolve.assert_awaited_once()
    viewer.open('sahid4u', 'https://mycima-my.com/?secure_stream=test')
    viewer.verify_direct()
    assert '/api/resolve-embed' not in viewer.requests
    print('EgyDead, FaselHD movies and episodes, and Streamtape metadata-only resolution OK')


def resolved_mirrors(viewer):
    page = viewer.page
    primary = 'https://uqload.vc/e/fixture123'
    second = 'https://vidmoly.org/embed-fixture.html'
    relay = '/api/proxy-stream?' + urlencode({'url': MOVIE})
    resolved = []

    def lookup(route):
        url = route.request.post_data_json['url']
        resolved.append(url)
        if url == primary:
            return route.fulfill(json={'url': 'https://cdn.example/expired.mp4', 'proxy_url': relay, 'ext': 'mp4'})
        assert url == second
        if mode == 'unavailable':
            return route.fulfill(status=502, json={})
        if mode == 'relay-only':
            return route.fulfill(json={'url': relay, 'proxy_url': relay, 'ext':'mp4'})
        return route.fulfill(json={'url': MOVIE, 'proxy_url':relay, 'ext': 'mp4'})

    pattern = '**/api/resolve-embed'
    page.route(pattern, lookup)
    try:
        for mode in ('direct', 'unavailable', 'relay-only'):
            resolved.clear()
            viewer.requests.clear()
            page.evaluate("""servers => {
                openModal('Mirrors');
                renderWatchPanel('wecima', {url:'https://mywecima1.homes/movie/fixture/'}, {servers});
            }""", [second, primary])
            viewer.playing()
            assert resolved == [primary, second], resolved
            assert 'cdn/expired.mp4' in viewer.requests
            if mode == 'direct':
                assert 'cdn/film.mp4' in viewer.requests and not PROXIES.intersection(viewer.requests)
            else:
                assert '/api/proxy-stream' in viewer.requests
                expect(page.locator('.player-resolve-btn')).to_have_attribute('data-src', primary)
            viewer.close_player()
    finally:
        page.unroute(pattern, lookup)
    print('A second player gets a direct attempt before the original relay, including a failed lookup OK')


def selection_and_switch(viewer):
    page = viewer.page
    # Start with 480p and exhaust its mirrors before trying a larger edition.
    viewer.requests.clear()
    page.evaluate("""url => {
        openModal('Mixed editions');
        renderWatchPanel('royaldrama', {url:'https://catalogue.example/movie'}, {
            servers:[{quality:'720p', url:'https://cdn.example/high.mp4'},
                     {quality:'480p', url:'https://cdn.example/expired.mp4'},
                     {quality:'480p', url}]
        });
    }""", MOVIE)
    viewer.verify_direct()
    assert viewer.requests.index('cdn/expired.mp4') < viewer.requests.index('cdn/film.mp4')
    assert 'cdn/high.mp4' not in viewer.requests and '/api/resolve-embed' not in viewer.requests

    # A manual server selection must never be silently replaced by a mirror.
    viewer.requests.clear()
    page.evaluate("""url => {
        openModal('Mirrors');
        renderWatchPanel('wecima', {url:'https://catalogue.example/movie'}, {
            servers:[{name:'One', url:'https://cdn.example/stream/master.m3u8'},
                     {name:'Two', url}, {name:'Three', url:'https://cdn.example/redirected/fragmented.m3u8'}]
        });
    }""", MOVIE)
    viewer.playing()
    viewer.block = {'film.mp4'}
    page.get_by_role('button', name='Two', exact=True).click()
    expect(page.locator('video')).to_have_attribute('data-delivery', 'fallback')
    viewer.playing()
    expect(page.get_by_role('button', name='Two', exact=True)).to_have_attribute('aria-pressed', 'true')
    assert 'cdn/fragmented.m3u8' not in viewer.requests
    viewer.close_player()
    viewer.block.clear()

    # Simulate a title with two published resolutions of the generated file.
    master = viewer.root / 'master.m3u8'
    original = master.read_text()
    master.write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=854x480\nstream.m3u8?lo\n'
                      '#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=1280x720\nstream.m3u8?hi\n')
    try:
        viewer.open('royaldrama', PLAYLIST)
        viewer.playing()
        picker = page.locator('.playback-picker select')
        expect(picker).to_have_value('480p')
        picker.select_option('720p')
        viewer.playing(1.2)
        assert not PROXIES.intersection(viewer.requests)
        # Emulate a fatal hls.js network error after the first frames.
        page.locator('video').evaluate("""v => {
            v._hls.trigger(Hls.Events.ERROR, {fatal:true, type:Hls.ErrorTypes.NETWORK_ERROR});
        }""")
        expect(page.locator('video')).to_have_attribute('data-delivery', 'fallback')
        viewer.playing(1.3)
        expect(picker).to_have_value('720p')
        assert page.locator('video').evaluate('v => !v._hls.autoLevelEnabled')
        assert viewer.requests.count('/api/resolve-embed') == 1, viewer.requests
        viewer.close_player()
    finally:
        master.write_text(original)
    print('Manual server choice and HLS quality survive fallback OK')


def hls_recovery(viewer, upstream):
    for url in (PLAYLIST, FMP4):
        name = Path(urlsplit(url).path).name
        upstream.clear()
        viewer.block = {name}
        viewer.open('royaldrama', url)
        viewer.playing()
        assert viewer.requests[:2] == ['cdn/' + name, '/api/resolve-embed'], viewer.requests
        assert upstream and all(path.endswith('.m3u8') for path in upstream), upstream
        expect(viewer.page.locator('video')).to_have_attribute('data-delivery', 'hybrid')
        viewer.page.locator('video').evaluate('v => v.currentTime = 3')
        viewer.playing(3.1)
        assert all(path.endswith('.m3u8') for path in upstream), upstream
        viewer.close_player()
    for blocked in ({'master.m3u8', 'stream0.ts'}, {'stream0.ts'}):
        upstream.clear()
        viewer.block = blocked
        viewer.open('wecima', PLAYLIST)
        viewer.playing()
        assert viewer.requests.count('cdn/stream0.ts') == 1, viewer.requests
        assert any(path.endswith('.ts') for path in upstream), upstream
        assert 'cdn/stream1.ts' not in viewer.requests, viewer.requests
        expect(viewer.page.locator('video')).to_have_attribute('data-delivery', 'fallback')
        viewer.close_player()
    viewer.block.clear()
    # The session belongs to the app. Only the provider's original URL may
    # reach the CDN, including when an authenticated playlist was needed.
    for url, ext in ((PLAYLIST, 'm3u8'), (MOVIE, 'mp4')):
        upstream.clear()
        player = 'https://vidmoly.to/embed-fixture.html'
        result = index.ResolvedVideo(url, ext=ext, media_referer=player,
                                     media_cookies=[{'domain':'cdn.example', 'name':'auth', 'value':'fixture'}])
        with patch.object(index.video_resolver, 'resolve', return_value=result) as resolve:
            viewer.block = {Path(urlsplit(url).path).name}
            viewer.open('wecima', player)
            viewer.playing()
            assert '/api/media-proxy' in viewer.requests
            assert viewer.requests.index('cdn/' + next(iter(viewer.block))) < viewer.requests.index('/api/media-proxy')
            resolve.assert_awaited_once()
            if ext == 'm3u8':
                assert upstream and all(path.endswith('.m3u8') for path in upstream), upstream
                expect(viewer.page.locator('video')).to_have_attribute('data-delivery', 'hybrid')
            viewer.close_player()
            viewer.block.clear()
    print('HLS playlist fallback, direct TS and fMP4 ranges, and blocked CDN fallback OK')


def file_recovery(viewer):
    page = viewer.page
    viewer.block = {'film.mp4'}
    viewer.open('sahid4u', MOVIE)
    viewer.playing()
    assert viewer.requests.index('cdn/film.mp4') < viewer.requests.index('/api/resolve-embed')
    assert viewer.requests.index('/api/resolve-embed') < viewer.requests.index('/api/proxy-stream')
    assert viewer.requests.count('/api/resolve-embed') == 1
    expect(page.locator('.player-resolve-status')).to_have_text('Server fallback')
    viewer.close_player()
    viewer.requests.clear()
    page.evaluate("""() => {
        openModal('Akwam');
        const url = 'https://ak.sv/download/7/fixture';
        const filePath = '/api/akwam-stream?' + new URLSearchParams({url,quality:'720p'});
        renderWatchPanel('akwam', {url, name:'Fixture'}, {filePath, servers:[{url}]});
    }""")
    viewer.playing()
    assert viewer.requests[0] == '/api/akwam-resolve-stream', viewer.requests
    assert viewer.requests.index('cdn/film.mp4') < viewer.requests.index('/api/akwam-stream')
    assert '/api/resolve-embed' not in viewer.requests
    viewer.close_player()
    viewer.block.clear()
    print('MP4 and Akwam try the original file before any relay request OK')


def interrupted_playback(viewer):
    page = viewer.page
    video = page.locator('video.player-direct-video')
    for pause in (False, True):
        viewer.open('wecima', MOVIE, 1.8)
        viewer.playing(1.85)
        video.evaluate("""v => {
            v.playbackRate = 1.25;
            v.muted = true;
            v.currentTime = 2.1;
        }""")
        viewer.playing(2.4)
        if pause:
            video.evaluate("""v => new Promise(done => {
                v.addEventListener('pause', () => done(), {once:true});
                v.pause();
            })""")
        # A new failed range can empty the element before its error event.
        video.evaluate("v => {v.src = 'https://cdn.example/expired.mp4'}")
        expect(video).to_have_attribute('data-delivery', 'fallback')
        page.wait_for_function("""paused => {
            const v = document.querySelector('video');
            return v && !v.ended && v.currentTime >= 2 && !v.seeking && v.paused === paused;
        }""", arg=pause)
        assert video.evaluate('v => v.muted && v.playbackRate === 1.25')
        assert viewer.requests.count('/api/resolve-embed') == 1, viewer.requests
        viewer.close_player()
    print('A lost direct file resumes with its position, pause, mute and speed OK')


def cancel_and_timeout(viewer):
    page = viewer.page
    held = []
    pattern = 'https://cdn.example/film.mp4*'
    page.route(pattern, lambda route: held.append(route))
    try:
        with page.expect_request(pattern):
            viewer.open('wecima', MOVIE)
        viewer.close_player()
        for route in held:
            route.abort()
        held.clear()
        with page.expect_request(pattern):
            viewer.open('wecima', MOVIE)
        # A non-responsive host should not leave the viewer on a black screen.
        page.wait_for_function("""() => {
            const v = document.querySelector('video');
            return v?.dataset.delivery === 'fallback' && (v.currentTime > .1 ||
                document.querySelector('.player-resolve-status')?.textContent === 'Press play to start.');
        }""", timeout=15000)
        # WebKit may require a fresh user gesture after the first request timed out.
        page.locator('video').evaluate('v => v.paused && v.play()')
        viewer.playing()
        assert viewer.requests.count('/api/resolve-embed') == 1, viewer.requests
        assert '/api/proxy-stream' in viewer.requests
        viewer.close_player()
    finally:
        page.unroute(pattern)
        for route in held:
            route.abort()
    print('Closing a pending video cancels recovery and a genuine stall falls back once OK')


def run(engine='chromium'):
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        root = Path(folder)
        make_video(root)
        with upstream_fixtures(root) as upstream, serve() as site:
            browser = getattr(pw, engine).launch(
                args=['--autoplay-policy=no-user-gesture-required'] if engine == 'chromium' else [])
            viewer = Viewer(browser, root, site)
            direct_catalogues(viewer)
            resolved_players(viewer)
            resolved_mirrors(viewer)
            selection_and_switch(viewer)
            hls_recovery(viewer, upstream)
            file_recovery(viewer)
            interrupted_playback(viewer)
            cancel_and_timeout(viewer)
            browser.close()


if __name__ == '__main__':
    run(*sys.argv[1:])

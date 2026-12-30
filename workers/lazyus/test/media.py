"""Exercise actual player and browser downloads against local silent video fixtures."""
import os
import re
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parents[1]
PUBLIC = HERE / 'public'
CSP = next(line.split(': ', 1)[1] for line in (PUBLIC / '_headers').read_text().splitlines()
           if 'Content-Security-Policy:' in line)
ORIGIN = 'https://s1.downet.net'
HLS = 'https://s1.egybestvid.com'
MOVIE = dict(source='akwam', type='movie', url='https://akwam.ss/movie/100/public', name='فيديو تجريبي')
EGYPT = dict(source='egydead', type='movie', url='https://egydead.ca/titles/8888/public', name='Demo')


class Handler(SimpleHTTPRequestHandler):
    # Serve only the built site on a loopback origin so service worker installs
    # exercise the browser's real fetch and download handling.
    def end_headers(self):
        self.send_header('Content-Security-Policy', CSP)
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, *args):
        pass


def make_fixtures(base):
    output = base / 'film.mp4'
    # A sparse, fast-seeking clip exercises the longer jumps on real frames.
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=0x26364d:s=160x90:r=4',
                    '-t', '1500', '-an', '-c:v', 'libx264', '-g', '12', '-threads', '1', '-movflags', '+faststart',
                    str(base / 'long.mp4')], check=True)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=24',
                    '-t', '6', '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '24',
                    '-movflags', '+faststart', str(output)], check=True)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(output), '-c', 'copy', '-f', 'hls',
                    '-hls_time', '2', '-hls_list_size', '0', '-hls_playlist_type', 'vod', str(base / 'vod.m3u8')], check=True)
    (base / 'master.m3u8').write_text('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=240000,RESOLUTION=160x90\nvod.m3u8\n')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(output), '-vf', 'scale=96:54', '-c:v', 'libx264',
                    '-g', '24', '-f', 'hls', '-hls_time', '2', '-hls_playlist_type', 'vod', str(base / 'small.m3u8')], check=True)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(output), '-vf', 'scale=854:480', '-c:v', 'libx264',
                    '-threads', '2', '-preset', 'ultrafast', '-g', '24', '-f', 'hls', '-hls_time', '2',
                    '-hls_playlist_type', 'vod', str(base / 'medium.m3u8')], check=True)
    (base / 'levels.m3u8').write_text(
        '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=240000,RESOLUTION=160x90\nvod.m3u8\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=1600000,RESOLUTION=854x480\nmedium.m3u8\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=85000,RESOLUTION=96x54\nsmall.m3u8\n')
    (base / 'protected.m3u8').write_text('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="never"\n#EXTINF:2,\nvod0.ts\n#EXT-X-ENDLIST\n')
    (base / 'live.m3u8').write_text('#EXTM3U\n#EXTINF:2,\nvod0.ts\n')
    (base / 'untrusted.m3u8').write_text('#EXTM3U\n#EXTINF:2,\nhttps://lazyus.vercel.app/never.ts\n#EXT-X-ENDLIST\n')
    return output.read_bytes()


def check_controls(page, width):
    video = page.locator('video.publisher-frame')
    action = lambda name: page.locator('.watch-ui [data-action="' + name + '"]')
    expect(action('play')).to_have_attribute('data-state', 'pause')
    action('play').click()
    expect(action('play')).to_have_attribute('data-state', 'play')
    assert video.evaluate('v => v.paused && !v.controls && v.duration === 1500')
    action('back-30').click()
    assert video.evaluate('v => v.currentTime') == 0
    action('forward-30').click()
    action('forward').click()
    expect(video).to_have_js_property('seeking', False)
    assert video.evaluate('v => v.currentTime') == 40
    expect(page.locator('.watch-now')).to_have_text('0:40')
    action('back').click()
    assert video.evaluate('v => v.currentTime') == 30
    action('play').focus()
    page.keyboard.press('Shift+ArrowRight')
    page.keyboard.press('ArrowLeft')
    assert video.evaluate('v => v.currentTime') == 50
    seek = page.locator('.watch-seek')
    box = seek.bounding_box()
    page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    expect(video).to_have_js_property('seeking', False)
    position = video.evaluate('v => v.currentTime')
    assert abs(position - 750) < 10, position
    page.locator('.watch-rate').select_option('1.5')
    action('mute').click()
    assert video.evaluate('v => v.muted && v.playbackRate === 1.5')
    action('settings').click()
    page.keyboard.press('Escape')
    expect(page.locator('.watch-settings')).to_be_hidden()
    expect(action('settings')).to_be_focused()
    action('settings').click()
    page.locator('.watch-fit').select_option('cover')
    video.evaluate("""v => {
        const track = v.addTextTrack('subtitles', 'Test captions', 'en');
        track.addCue(new VTTCue(0, 1499, 'Test line'));
    }""")
    action('settings').click()
    page.locator('.watch-captions').select_option(label='Test captions')
    assert video.evaluate("v => v.textTracks[0].mode === 'showing'")
    action('settings').click()
    expect(video).to_have_attribute('src', re.compile(r'480\.mp4$'))
    page.locator('.watch-quality').select_option(label='720p')
    expect(video).to_have_attribute('src', re.compile(r'video\.mp4$'))
    expect(video).to_have_js_property('duration', 1500)
    expect(video).to_have_js_property('seeking', False)
    assert video.evaluate('''(v, position) => v.muted && v.paused && v.playbackRate === 1.5 &&
        Math.abs(v.currentTime - position) < 0.25 && v.style.objectFit === 'cover' ''', position)
    expect(page.locator('.watch-ui')).to_have_count(1)
    for test_width in ([320, 390, 600, 844] if width == 390 else [1024, 1366]):
        page.set_viewport_size({'width':test_width, 'height':860})
        assert page.locator('.watch-ui').evaluate("""layer => {
            const frame = layer.getBoundingClientRect();
            const nodes = [...layer.querySelectorAll('button, select, input')].filter(el => el.offsetWidth);
            return nodes.every(node => {
                const r = node.getBoundingClientRect();
                return r.left >= frame.left - 1 && r.right <= frame.right + 1 &&
                    r.top >= frame.top - 1 && r.bottom <= frame.bottom + 1 && r.width >= 24 && r.height >= 24;
            });
        }"""), test_width
    page.set_viewport_size({'width':width, 'height':860})
    if page.evaluate('document.fullscreenEnabled'):
        action('fullscreen').click()
        expect(page.locator('.watch-stage:fullscreen')).to_have_count(1)
        action('back-30').click()
        assert abs(video.evaluate('v => v.currentTime') - (position - 30)) < 0.25
        action('fullscreen').click()
        expect(page.locator('.watch-stage:fullscreen')).to_have_count(0)
    action('play').click()
    expect(action('play')).to_have_attribute('data-state', 'pause')
    expect(page.locator('.watch-stage')).to_have_class(re.compile(r'\bwatch-idle\b'), timeout=5500)
    page.keyboard.press('k')
    expect(action('play')).to_have_attribute('data-state', 'play')
    page.keyboard.press('ArrowDown')
    expect(seek).to_be_focused()
    page.keyboard.press('ArrowDown')
    expect(action('mute')).to_be_focused()
    for _ in range(3 if width > 580 else 2):
        page.keyboard.press('ArrowRight')
    expect(action('settings')).to_be_focused()
    page.keyboard.press('Enter')
    page.keyboard.press('ArrowDown')
    expect(page.locator('.watch-quality')).to_be_focused()
    page.keyboard.press('Escape')
    last = video.evaluate('v => v.currentTime')
    page.locator('#closeModal').click()
    expect(page.locator('.watch-ui')).to_have_count(0)
    page.evaluate('item => PublicPlayer.open(item, true)', MOVIE)
    expect(page.locator('.watch-resume')).to_be_visible()
    assert abs(video.evaluate('v => v.currentTime') - last) < 2
    page.locator('.watch-resume').click()
    assert video.evaluate('v => v.currentTime') < 2
    page.locator('#closeModal').click()
    print(width, '25-minute MP4: transport, timeline, settings, keyboard, fullscreen and quality resume passed', flush=True)


def check(browser, base, host, width, sw=True):
    content = (base / 'film.mp4').read_bytes()
    long_clip = (base / 'long.mp4').read_bytes()
    errors, forbidden, requests, visits = [], [], [], []
    context = browser.new_context(viewport={'width': width, 'height': 860}, accept_downloads=True,
                                  service_workers='allow' if sw else 'block')
    page = context.new_page()
    page.set_default_timeout(10000)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text[:230]) if 'Content Security Policy' in m.text else None)
    mode = 'normal'

    def handle(route):
        request = route.request
        u = urlsplit(request.url)
        path = unquote(u.path)
        if (u.hostname or '').endswith('vercel.app') or path.startswith('/api/') or path == '/never':
            forbidden.append(path)
            return route.abort()
        if u.hostname in ('s1.downet.net', 's1.egybestvid.com', 'mycima-my.com'):
            requests.append((path, request.resource_type))
            if path == '/failed.mp4':
                return route.fulfill(status=403, body='')
            if path == '/bad.mp4':
                return route.fulfill(content_type='application/octet-stream', body=b'<html>Login required</html>'*24,
                                     headers={'Access-Control-Allow-Origin':'*'})
            headers = {'Access-Control-Allow-Origin':'*', 'Accept-Ranges':'bytes'}
            if path == '/nocors.mp4':
                headers['Access-Control-Allow-Origin'] = 'https://source.example'
            if u.hostname == 's1.egybestvid.com':
                file = base / path.lstrip('/')
                assert file.parent == base and file.is_file(), path
                mimetype = 'application/vnd.apple.mpegurl' if path.endswith('.m3u8') else 'video/mp2t'
                return route.fulfill(body=file.read_bytes(), content_type=mimetype, headers=headers)
            if path == '/large.mp4':
                return route.fulfill(content_type='application/octet-stream', body=large, headers=headers)
            clip = long_clip if mode == 'controls' else content
            region = re.match(r'bytes=(\d+)-(\d*)', request.headers.get('range', ''))
            start = int(region[1]) if region else 0
            stop = min(int(region[2]) + 1, len(clip)) if region and region[2] else len(clip)
            if region:
                headers['Content-Range'] = f'bytes {start}-{stop-1}/{len(clip)}'
            return route.fulfill(body=clip[start:stop], status=206 if region else 200, content_type='video/mp4', headers=headers)
        if u.netloc != urlsplit(host).netloc:
            if request.resource_type == 'document':
                visits.append(u.hostname)
            return route.abort()
        if not path.startswith('/catalogue/'):
            if path.startswith('/save/'):
                forbidden.append('/save/ reached the network')
                return route.abort()
            return route.continue_()
        target = parse_qs(u.query).get('url', [''])[0]
        if path == '/catalogue/akwam/search':
            return route.fulfill(json={'page':{'html':'''
                <div class="entry-box"><a href="/movie/105/old"><h2 class="entry-title">Demo</h2></a><b class="year">2021</b></div>
                <div class="entry-box"><a href="/movie/106/dub"><h2 class="entry-title">Demo مدبلج</h2></a><b class="year">2022</b></div>
                <div class="entry-box"><a href="/movie/107/bad"><h2 class="entry-title">Demo</h2></a><b class="year">2022</b><span>HDTC</span></div>
                <div class="entry-box"><a href="/movie/108/right"><h2 class="entry-title">Demo</h2></a><b class="year">2022</b></div>'''}})
        if path == '/catalogue/akwam/title':
            if mode == 'twins':
                return route.fulfill(json={'page':{'html':'''
                    <a href="#tab-7">720p</a><div id="tab-7">
                        <a href="/watch/7/100/movie">Watch</a><a href="/download/7/100/movie">340 MB</a>
                        <a href="/watch/8/100/movie">Watch</a><a href="/download/8/100/movie">966 MB</a>
                    </div>'''}})
            if '/series/' in target:
                return route.fulfill(json={'page':{'html':'''
                    <a href="/episode/101/example/الحلقة-6">السادسة</a>
                    <a href="/episode/100/example">حلقة ٤ : مثال</a>
                    <a href="/episode/99/example">Episode 3</a>'''}})
            film_id = '108' if '/movie/108/' in target else '100'
            if '/episode/' in target:
                film_id = target.split('/episode/')[1].split('/')[0]
            return route.fulfill(json={'page':{'html':f'''
                <a href="#tab-7">720p</a><div id="tab-7">
                  <a href="/watch/7/{film_id}/movie">Watch</a><a href="/download/7/{film_id}/movie">Download</a>
                </div><a href="#tab-4">480p</a><div id="tab-4">
                  <a href="/watch/4/{film_id}/movie">Watch</a><a href="/download/4/{film_id}/movie">Download</a>
                </div><a href="/watch/9/999/another-film">1080p</a>'''}})
        if path == '/catalogue/akwam/edition':
            if mode == 'twins':
                assert '/download/' in target
                return route.fulfill(json={'page':{'files':[{'url':ORIGIN + '/' + target.split('/')[4] + '.mp4'}]}})
            suffix = mode if mode in ('bad', 'nocors', 'large') else 'video'
            medium = 'failed' if mode == 'retry' and '/watch/4/' in target else '480'
            return route.fulfill(json={'page':{'files':[
                {'url':ORIGIN + '/' + suffix + '.mp4', 'quality':'720p'},
                {'url':ORIGIN + '/' + medium + '.mp4', 'quality':'480p'},
                {'url':'https://evil.example/file.mp4', 'quality':'2160p'}]}})
        if path == '/catalogue/egydead/title':
            return route.fulfill(json={'page':{'title':{'id':8888,'name':'Demo','videos':[
                {'src':'https://egybestvid.com/embed-Sample.html'}]}}})
        if path == '/catalogue/egydead/edition':
            assert target == 'https://egybestvid.com/embed-Sample.html'
            if mode == 'alternative':
                return route.fulfill(status=503, body='')
            if mode == 'levels':
                return route.fulfill(json={'page':{'files':[{'url':HLS + '/levels.m3u8', 'quality':''}]}})
            return route.fulfill(json={'page':{'files':[{'url':HLS + '/master.m3u8', 'quality':''}]}})
        if path == '/catalogue/sahid4u/title':
            return route.fulfill(json={'page':{'html':'''
                <ul class="WatchServersList"><li data-watch="https://other.example/old"></li></ul>
                <div class="List--Download--Wecima--Single"><a href="https://mycima-my.com/?secure_stream=test">720p</a></div>'''}})
        if path == '/catalogue/faselhd/title':
            return route.fulfill(json={'page':{'html':'<div class="cinema-download"><a href="https://1cloudfile.com/demo">File host</a></div>'}})
        if path in ('/catalogue/wecima/title', '/catalogue/royaldrama/title'):
            return route.fulfill(json={'page':{'html':'''
                <div id="player"><iframe src="https://player.example/demo"></iframe></div>
                <a href="/downloads.php?vid=abc">Downloads</a>
                <a href="/downloads.php?vid=wrong">Other movie</a>'''}})
        if path.endswith('/downloads'):
            return route.fulfill(json={'page':{'html':'<ul class="downloadlist"><li><a href="https://files.example/film">Host A</a></li></ul>'}})
        return route.fulfill(status=503, body='')

    context.route('**/*', handle)
    def show(item, play=False):
        page.evaluate('([item,play]) => PublicPlayer.open(item, play)', [item, play])

    def playing(position, suffix=''):
        page.evaluate("""([position, suffix]) => new Promise((resolve, reject) => {
            const timer = setTimeout(() => reject(Error("Video didn't advance")), 9000);
            function tick() {
                const v = document.querySelector('video.publisher-frame');
                if (v && v.currentSrc.endsWith(suffix) && v.currentTime > position) {
                    clearTimeout(timer);
                    resolve(true);
                } else requestAnimationFrame(tick);
            }
            tick();
        })""", [position, suffix])

    def download(button, expected, extension):
        try:
            # Playwright transfers the synthetic 33 MiB response to the browser
            # over its own protocol before the application receives any bytes.
            timeout = 45000 if len(expected) > 32 * 1024 * 1024 else 14000
            with page.expect_download(timeout=timeout) as event:
                button.click()
            value = event.value
            assert value.suggested_filename.endswith(extension), value.suggested_filename
            assert value.failure() is None
            assert value.path().read_bytes() == expected, (value.suggested_filename, value.path().stat().st_size, len(expected))
            return value
        except BaseException:
            print('Save result', page.locator('#modalList').inner_text()[-350:], requests[-9:], flush=True)
            raise

    try:
        page.goto(host + '/', wait_until='domcontentloaded')
        expect(page.locator('.feature').first).to_be_visible()
        if width == 390:
            # Cover browsers that have MediaSource but no native HLS support.
            page.evaluate("""() => {
                const canPlayType = HTMLMediaElement.prototype.canPlayType;
                HTMLMediaElement.prototype.canPlayType = function(type) {
                    if (/mpegurl/i.test(type)) return '';
                    return canPlayType.call(this, type);
                };
            }""")
        show(MOVIE)
        page.locator('.publisher-downloads summary').click()
        buttons = page.locator('.publisher-save')
        expect(buttons).to_have_count(2)
        assert page.locator('.publisher-downloads').evaluate('v => v.scrollWidth <= v.clientWidth + 1')
        value = download(buttons.first, content, '.mp4')
        assert '720p' in value.suggested_filename and 'تجريبي' in value.suggested_filename, value.suggested_filename
        if sw:
            assert '/save/' in value.url, value.url[:55]
        print(width, 'MP4 bytes match', len(content), 'SW' if sw else 'without service worker', flush=True)
        if os.environ.get('LARGE_MEDIA'):
            # A valid free-space atom crosses the in-memory fallback ceiling.
            length = 33 * 1024 * 1024
            large = content + length.to_bytes(4, 'big') + b'free' + bytes(length - 8)
            if not sw:
                page.evaluate("""async () => {
                    const root = await navigator.storage.getDirectory();
                    const folder = await root.getDirectoryHandle('lazyus-downloads', {create:true});
                    await folder.getFileHandle((Date.now()-90000000) + '-' + crypto.randomUUID() + '.part', {create:true});
                    await folder.getFileHandle('unrelated', {create:true});
                }""")
            mode = 'large'
            show(MOVIE)
            page.locator('.publisher-downloads summary').click()
            download(buttons.first, large, '.mp4')
            if not sw:
                assert page.evaluate("""async () => {
                    const root = await navigator.storage.getDirectory();
                    const folder = await root.getDirectoryHandle('lazyus-downloads');
                    const keys = [];
                    for await (const key of folder.keys()) keys.push(key);
                    return keys.includes('unrelated') && keys.length === 2;
                }""")
            print(width, 'large transfer matches', len(large), flush=True)
        mode = 'controls'
        page.locator('#closeModal').click()
        if width == 390:
            page.locator('#languageBtn').click()
        show(MOVIE, True)
        playing(.1)
        check_controls(page, width)
        if width == 390:
            page.locator('#languageBtn').click()
        # The grouped result offers a direct choice, yet the title and save
        # buttons are still available. A slow/broken catalogue is independent.
        film = dict(MOVIE, name='Demo', year='2022', url='https://akwam.ss/movie/108/right')
        second = dict(film, source='sahid4u', url='https://shahid4u.fans/فيلم-اختبار/')
        page.evaluate('items => showChoices(items)', [film, second])
        choices = page.locator('.choice-editions .movie-quality')
        expect(choices).to_have_text(['480p', '720p', '720p'])
        expect(page.locator('.choice .fav-toggle')).to_have_count(2)
        expect(page.locator('video, iframe.publisher-frame')).to_have_count(0)
        page.set_viewport_size({'width':320, 'height':640})
        assert page.locator('#modalList').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.set_viewport_size({'width':width, 'height':860})
        choices.first.click()
        playing(.1, '/480.mp4')
        video = page.locator('video.publisher-frame')
        video.evaluate('v => { v.pause(); v.currentTime = 34; v.playbackRate = 1.25 }')
        expect(video).to_have_js_property('seeking', False)
        page.locator('.movie-sources summary').click()
        page.locator('.movie-source[data-source=sahid4u] .movie-quality').click()
        page.wait_for_function("""() => {
            const video = document.querySelector('video.publisher-frame');
            return state.activeItem.source === 'sahid4u' && video?.readyState >= 2 && video.currentTime >= 33.9;
        }""")
        assert video.evaluate('v => v.paused && v.playbackRate === 1.25 && v.currentTime < 34.1')
        page.locator('#modalBackBtn').click()
        expect(page.locator('.movie-sources[open]')).to_be_visible()
        page.locator('#modalBackBtn').click()
        expect(choices).to_have_count(3)
        choices.last.click()
        playing(.1, 'secure_stream=test')
        assert page.evaluate('state.activeItem.source') == 'sahid4u'
        page.locator('#closeModal').click()
        print(width, 'Grouped editions, paused position across providers and back navigation passed', flush=True)
        mode = 'retry'
        show(MOVIE, True)
        playing(.12)
        video = page.locator('video.publisher-frame')
        assert video.evaluate('v => v.videoWidth === 160 && v.videoHeight === 90')
        expect(page.locator('.watch-long-skip').first).to_be_hidden()
        assert any(path == '/failed.mp4' for path, _ in requests)
        video.evaluate('v => {v.playbackRate=1.25;v.currentTime=2.5}')
        page.get_by_role('button', name='Watch 480p', exact=True).click()
        playing(2.49, '480.mp4')
        assert video.evaluate('v => v.playbackRate') == 1.25
        page.locator('#closeModal').click()
        mode = 'normal'
        show(EGYPT)
        page.locator('.publisher-downloads summary').click()
        expect(buttons.first).to_be_visible()
        ts = b''.join(p.read_bytes() for p in sorted(base.glob('vod*.ts')))
        download(buttons.first, ts, '.ts')
        print(width, 'HLS VOD download bytes match', len(ts), flush=True)
        page.locator('button.publisher-play').click()
        playing(.15)
        if width == 390:
            assert video.evaluate('v => !!v._hls')
        assert video.evaluate('v => v.videoWidth === 160 && v.videoHeight === 90')
        video.evaluate('v => {v.currentTime=3.25}')
        playing(3.35)
        page.locator('#closeModal').click()
        print(width, 'HLS played and seeked', flush=True)
        if width == 390:
            mode = 'levels'
            show(EGYPT, True)
            playing(.1)
            page.locator('[data-action=settings]').click()
            quality = page.locator('.watch-quality')
            expect(quality.locator('option')).to_have_count(4)
            expect(quality.locator('option:checked')).to_have_text('480p')
            expect(video).to_have_js_property('videoHeight', 480)
            quality.select_option(label='54p')
            expect(video).to_have_js_property('videoHeight', 54)
            page.locator('[data-action=settings]').click()
            quality.select_option(label='90p')
            expect(video).to_have_js_property('videoHeight', 90)
            page.locator('[data-action=settings]').click()
            quality.select_option(label='Auto')
            assert video.evaluate('v => v._hls.autoLevelEnabled')
            page.locator('#closeModal').click()
            print('HLS manual and automatic quality selection passed', flush=True)
            mode = 'normal'
        for name in ('protected','untrusted','live'):
            result = page.evaluate('''async url => PublicSave.choices({servers:[{url}],downloads:[]},
                new AbortController().signal)''', HLS + '/' + name + '.m3u8')
            assert not result, (name, result)
        for mode in ('bad','nocors'):
            show(MOVIE)
            page.locator('.publisher-downloads summary').click()
            buttons.first.click()
            expect(page.locator('.publisher-file .file-message').first).to_contain_text('Open the file')
        mode = 'twins'
        show(MOVIE)
        page.locator('.publisher-downloads summary').click()
        expect(buttons).to_have_count(2)
        expect(buttons.first).to_contain_text('340 MB')
        expect(buttons.last).to_contain_text('966 MB')
        page.get_by_role('button', name='Watch 720p · 966 MB').click()
        playing(.1, '/8.mp4')
        mode = 'alternative'
        show(dict(EGYPT, year='2022'))
        # A live metadata hit is not sufficient when its playlist is gone.
        expect(page.locator('.publisher-play, .publisher-frame')).to_have_count(0)
        expect(page.locator('.movie-sources[open]')).to_be_visible()
        expect(page.locator('.publisher-note').first).to_contain_text('Playback is unavailable')
        page.locator('.publisher-downloads summary').click()
        expect(buttons).to_have_count(2)
        expect(page.locator('.publisher-downloads .publisher-note')).to_contain_text('Akwam')
        assert page.evaluate('state.activeItem.source') == 'egydead' and not visits
        choices = page.locator('.movie-source[data-source=akwam] button')
        expect(choices).to_have_text(['480p','720p'])
        choices.first.click()
        playing(.1, '/480.mp4')
        assert page.evaluate('state.activeItem.url') == 'https://akwam.ss/movie/108/right'
        page.locator('#modalBackBtn').click()
        expect(page.locator('.movie-sources[open]')).to_be_visible()
        choices.last.click()
        playing(.1, '/video.mp4')
        assert page.evaluate('state.activeItem.url') == 'https://akwam.ss/movie/108/right'
        mode = 'normal'
        show(dict(MOVIE, type='series', url='https://akwam.ss/series/14/example'))
        page.get_by_role('button', name='Download season').click()
        expect(page.locator('.season-progress span')).to_have_text('3 of 3 available')
        assert page.locator('select[aria-label=From] option').all_text_contents() == ['3','4','6']
        page.locator('.season-preference select').select_option(label='480p')
        page.locator('select[aria-label=From]').select_option(label='4')
        page.locator('select[aria-label=To]').select_option(label='4')
        expect(page.locator('.selection-count')).to_contain_text('1 selected')
        download(page.locator('.save-links'), (ORIGIN + '/480.mp4\n').encode(), '.txt')
        download(page.locator('.download-selected'), content, '.mp4')
        page.locator('#modalBackBtn').click()
        expect(page.locator('.season-button')).to_be_visible()
        for source, domain in [('royaldrama','w13.royal-drama.com'), ('wecima','mywecima1.homes')]:
            show(dict(MOVIE, source=source, url='https://' + domain + '/watch.php?vid=abc'))
            page.locator('.publisher-downloads summary').click()
            expect(page.locator('a[href="https://files.example/film"]')).to_have_count(1)
            expect(page.locator('a[href*="vid=wrong"]')).to_have_count(0)
        show(dict(MOVIE, source='faselhd', url='https://faselhd.online/فيلم-اختبار/'))
        expect(page.locator('a[href="https://1cloudfile.com/demo"]')).to_have_count(1)
        show(dict(MOVIE, source='sahid4u', url='https://shahid4u.fans/فيلم-اختبار/'), True)
        playing(.12)
        page.locator('.publisher-downloads summary').click()
        expect(page.locator('a.publisher-save')).to_have_attribute('href','https://mycima-my.com/?secure_stream=test')
        expect(page.locator('a.publisher-save')).to_contain_text('Open & save')
        assert not visits and not errors and not forbidden, (visits, errors, forbidden)
        print(width, 'quality, fallback, seasons, providers, blocked unsafe files, no retired API or Vercel passed', flush=True)
    except BaseException:
        print('Diagnostics', errors[:4], forbidden, visits, requests[-8:], flush=True)
        raise
    finally:
        context.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        base = Path(temp)
        make_fixtures(base)
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(PUBLIC)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            engine = sys.argv[1] if len(sys.argv) > 1 else 'chromium'
            browser = getattr(pw, engine).launch()
            host = sys.argv[2].rstrip('/') if len(sys.argv) > 2 else 'http://127.0.0.1:' + str(server.server_port)
            check(browser, base, host, 1366, sw=engine == 'chromium')
            check(browser, base, host, 390, sw=False)
            browser.close()
        finally:
            server.shutdown()
            server.server_close()

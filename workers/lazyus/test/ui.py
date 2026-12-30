"""Exercise the published UI offline. No media or requests leave the test browser."""
import json
import re
import subprocess
import sys
import tempfile
import mimetypes
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from playwright.sync_api import sync_playwright, expect

PUBLIC = Path(__file__).resolve().parents[1] / 'public'
HOST = 'catalogue.test'
CSP = next(line.split(': ', 1)[1] for line in (PUBLIC / '_headers').read_text().splitlines()
           if 'Content-Security-Policy:' in line)
RELEASES = json.loads((PUBLIC / 'releases.json').read_text())
TITLES = {
    'akwam':'https://akwam.ss/movie/8888/local-fixture',
    'egydead':'https://egydead.ca/titles/8888/local-fixture/season/2/episode/3',
    'faselhd':'https://faselhd.online/' + quote('حلقة-اختبار-3') + '/',
    'sahid4u':'https://shahid4u.fans/' + quote('فيلم-اختبار') + '/',
    'wecima':'https://mywecima1.homes/watch.php?vid=test-3',
    'royaldrama':'https://w13.royal-drama.com/watch.php?vid=episode-8',
}


def quality_listing(source, action):
    poster = 'https://image.tmdb.org/t/p/w342/sample.jpg'
    # More than one full row of camera editions before an eligible title.
    qualities = ['CAM', 'HdTc', 'HD-TS', 'HDCAM', 'CAMRip', 'HD TC', 'HD.TS', 'HD_CAM',
                 'HDTS 1080p', 'نسخةCAM', 'hdcamrip', 'HD\u200fTS', 'HDTV']
    cards = []
    for i, quality in enumerate(qualities, 1):
        name = 'فيلم The Cameraman' if quality == 'HDTV' else f'فيلم Blocked {i}'
        image = f'<img src="{poster}" alt="{name}">'
        if source == 'egydead':
            cards.append({'model_type':'title', 'id':i, 'name':name, 'quality':quality, 'poster':poster})
        elif source == 'akwam':
            cards.append(f'''<div class="entry-box"><span class="label quality">{quality}</span>
                <a href="/movie/{i}/title">{image}</a><h3 class="entry-title">{name}</h3></div>''')
        elif source == 'sahid4u':
            cards.append(f'''<div class="Thumb--GridItem"><span data-quality="{quality}"></span>
                <a href="/فيلم-title-{i}/" title="{name}">{image}</a></div>''')
        elif source == 'faselhd':
            cards.append(f'''<article class="cinema-card">{image}<span class="cinema-quality">{quality}</span>
                <div class="cinema-card-caption"><h3><a href="/فيلم-title-{i}/">{name}</a></h3></div></article>''')
        else:
            cards.append(f'''<li><div class="pm-video-thumb"><a href="/watch.php?vid={i}" title="{name}">
                <div class="pm-video-labels"><span class="hot">{quality}</span></div>{image}</a></div>
                <div class="caption"><a href="/watch.php?vid={i}">{name}</a></div></li>''')
    if source == 'egydead':
        if action == 'search':
            return {'results':cards}
        return {'channel':{'content':{'data':[{'content':{'data':cards}}]}}}
    return {'html':'<ul id="pm-grid">' + ''.join(cards) + '</ul>'}


def check_quality(page):
    def listing(route):
        source, action = urlparse(route.request.url).path.split('/')[-2:]
        if action in ('series', 'trending'):
            return route.fulfill(status=503, body='')
        route.fulfill(json={'updated':1, 'page':quality_listing(source, action)})

    page.route('**/catalogue/**', listing)
    try:
        for source in TITLES:
            data = page.evaluate("""async source => {
                const fresh = await PublicDirectory.fresh(source, source + '?group=main');
                if (source === 'akwam') Object.assign(fresh.sections,
                    (await PublicDirectory.fresh(source, source + '?group=arabic')).sections);
                const search = await PublicDirectory.search(source, 'Blocked', 'movie');
                return {names:Object.values(fresh.sections).flatMap(s => s.items.map(item => item.name)),
                    search:search.some(item => item.name.includes('Blocked')),
                    backup:Object.keys(publishedListings[source]).map(k => PublicDirectory.saved(source, k).length)};
            }""", source)
            assert data['names'] and all('Cameraman' in name for name in data['names']), (source, data)
            assert data['search'] and set(data['backup']) == {12}, (source, data)
        assert page.evaluate("""() => {
            const hidden = Object.values(publishedListings).flatMap(Object.values).flat().filter(x => x.quality);
            const visible = Object.values(discovery.selection()).filter(Array.isArray).flat();
            return hidden.length > 0 && !visible.some(x => hidden.some(h => h.url === x.url));
        }""")
    finally:
        page.unroute('**/catalogue/**', listing)


def check(browser, width, film):
    context = browser.new_context(viewport={'width':width,'height':860}, service_workers='block')
    page = context.new_page()
    page.set_default_timeout(4800)
    errors, forbidden, loads, visits, failed_files, held = [], [], [], [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda msg: errors.append(msg.text[:220]) if 'Content Security Policy' in msg.text else None)
    mode = 'offline'

    def handle(route):
        request = route.request
        target = urlparse(request.url)
        path = unquote(target.path)
        if (target.hostname or '').endswith('vercel.app') or path.startswith('/api/'):
            forbidden.append(request.url)
            return route.abort()
        if target.hostname == 'cdn.example' and path == '/failed.mp4':
            failed_files.append(path)
            return route.fulfill(status=403, body='')
        if target.hostname == 's1.downet.net' and path == '/fixture.mp4':
            if mode in ('stall', 'slow-start') and not (mode == 'slow-start' and '480' in target.query):
                held.append(route)
                return
            loads.append(target.hostname)
            region = re.match(r'bytes=(\d+)-(\d*)',request.headers.get('range',''))
            start = int(region[1]) if region else 0
            stop = int(region[2]) + 1 if region and region[2] else len(film)
            headers = {'Accept-Ranges':'bytes'}
            if region:
                headers['Content-Range'] = f'bytes {start}-{stop-1}/{len(film)}'
            return route.fulfill(body=film[start:stop], status=206 if region else 200, content_type='video/mp4',headers=headers)
        if target.hostname != HOST:
            if request.resource_type == 'document':
                if request.frame == page.main_frame:
                    visits.append(request.url)
                    assert 'referer' not in request.headers
                loads.append(target.hostname)
                return route.fulfill(content_type='text/html', body='<p>External player fixture</p>')
            return route.abort()
        if path.startswith('/catalogue/'):
            if mode == 'failure' and path.endswith('/title'):
                file = 'https://cdn.example/failed.mp4'
                if path == '/catalogue/egydead/title':
                    return route.fulfill(json={'page':{'title':{'id':8888}, 'episode':{'videos':[{'src':file}]}}})
                if path == '/catalogue/akwam/title':
                    return route.fulfill(json={'page':{'html':'<a href="/watch/12/8888/fixture">720p</a>'}})
                return route.fulfill(json={'page':{'html':'<div id="player"><iframe src="' + file + '"></iframe></div>'}})
            if mode == 'slow-start' and path == '/catalogue/akwam/title':
                return route.fulfill(json={'page':{'html':"""
                  <a href="/watch/10/8888/fixture">1080p</a><a href="/watch/12/8888/fixture">720p</a>
                  <a href="/watch/13/8888/fixture">480p</a><a href="/watch/14/8888/fixture">360p</a>
                  <a href="/watch/15/8888/fixture">240p</a>"""}})
            if mode == 'slow-start' and path == '/catalogue/akwam/edition':
                if '/10/' in unquote(target.query):
                    held.append(route)
                    return
                size = '480' if '/13/' in unquote(target.query) else '720'
                return route.fulfill(json={'page':{'files':[{'quality':size+'p',
                    'url':'https://s1.downet.net/fixture.mp4?q='+size}]}})
            if mode == 'switch' and path == '/catalogue/akwam/title':
                return route.fulfill(json={'page':{'html':"""
                  <a href="/watch/12/8888/fixture">720p</a><a href="/watch/13/8888/fixture">480p</a>
                """}})
            if mode == 'switch' and path == '/catalogue/akwam/edition':
                return route.fulfill(json={'page':{'files':[{'quality':'480p' if '13' in target.query else '720p',
                                                              'url':'https://s1.downet.net/fixture.mp4'}]}})
            if mode in ('live', 'stall') and path == '/catalogue/akwam/edition':
                return route.fulfill(json={'page':{'files':[
                    {'quality':'1080p','url':'https://s1.downet.net/incorrect.mp4'},
                    {'quality':'720p','url':'https://s1.downet.net/fixture.mp4'},
                ]}})
            if mode == 'live' and path == '/catalogue/akwam/search':
                return route.fulfill(json={'page':{'html':"""
                  <div class="entry-box"><a href="/movie/8888/local-fixture">
                    <img src="https://img-akwam.dl365s.com/image.png">
                    <h2 class="entry-title">Local Fixture</h2></a></div>
                  <div class="entry-box"><a href="https://other.example/movie/1234/foreign">
                    <h2 class="entry-title">Wrong Host</h2></a></div>
                """}})
            if mode in ('live', 'stall') and path == '/catalogue/akwam/title':
                return route.fulfill(json={'page':{'html':"""
                  <a href="#tab-1">720p</a><div id="tab-1">
                    <a href="/watch/12/8888/fixture">Play</a><a href="/download/12/8888/fixture">Download</a>
                    <a href="https://other.example/download/99/wrong">Bad download</a>
                  </div><script>throw Error("must stay inert")</script>"""}})
            return route.fulfill(status=503,body='')
        file = (PUBLIC / (path.lstrip('/') or 'index.html')).resolve()
        if not file.is_relative_to(PUBLIC) or not file.is_file():
            errors.append('Missing static asset ' + path)
            return route.fulfill(status=404,body='')
        return route.fulfill(body=file.read_bytes(), content_type=mimetypes.guess_type(str(file))[0] or 'application/octet-stream',
                             headers={'Content-Security-Policy':CSP})

    context.route('**/*', handle)
    try:
        page.goto('https://' + HOST + '/', wait_until='domcontentloaded')
        expect(page.locator('.feature').first).to_be_visible()
        expect(page.locator('.poster').nth(12)).to_be_attached()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
        assert page.evaluate('Object.keys(publishedListings).length') == 6
        check_quality(page)
        assert page.evaluate('Object.values(publishedListings).flatMap(Object.values).flat().filter(x=>!PublicDirectory.title(x.source,x.url)).map(x=>x.source)') == []
        # Search, open a season and episode using the stored release index.
        page.locator('#searchInput').fill('House of the Dragon')
        page.locator('#searchInput').press('Enter')
        card = page.locator('#resultsGrid .result-item').filter(has_text='House of the Dragon').filter(has_text='EgyDead').first
        expect(card).to_be_visible()
        card.click()
        if page.locator('#modalList .choice').count():
            page.locator('#modalList .choice').filter(has_text='EgyDead').first.locator('button').first.click()
        expect(page.locator('#modalList .list-item').first).to_contain_text('Season')
        page.locator('#modalList .list-item').first.click()
        expect(page.locator('#modalList .list-item').first).to_contain_text('E1')
        page.locator('#modalList .list-item').first.click()
        expect(page.locator('.publisher-play')).to_be_visible()
        assert loads == []
        expect(page.locator('button.publisher-play')).to_contain_text('Watch on EgyDead')
        link = page.locator('a.publisher-source')
        assert '/season/1/episode/1' in link.get_attribute('href')
        assert link.get_attribute('rel') == 'noreferrer'
        assert page.locator('a[href^="https://egybestvid.com/embed-"]').count() == 1
        expect(page.locator('.publisher-frame')).to_have_count(0)
        page.locator('#modalBackBtn').click()
        expect(page.locator('.publisher-frame')).to_have_count(0)
        page.locator('#closeModal').click()
        # Simulate the live catalogue without contacting any provider.
        mode = 'live'
        page.locator('#searchInput').fill('Local Fixture')
        page.locator('#searchInput').press('Enter')
        expect(page.locator('#resultsGrid .title-info')).to_have_count(1)
        page.locator('#resultsGrid .title-info').filter(has_text='Local Fixture').first.click()
        expect(page.locator('.publisher-play')).to_contain_text('720p')
        downloads = page.locator('#modalList a[href*="/download/"]')
        expect(downloads).to_have_count(1)
        assert downloads.first.get_attribute('href') == 'https://akwam.ss/download/12/8888/fixture'
        assert not page.locator('#modalList a[href*="other.example"]').count()
        page.locator('button.publisher-play').click()
        video = page.locator('video.publisher-frame')
        expect(video).to_be_visible()
        video.evaluate("""v => new Promise((resolve, reject) => {
            const test = () => { if (v.currentTime > 0.12) { clearTimeout(timer); v.removeEventListener('timeupdate',test); resolve(true); } };
            const timer = setTimeout(() => reject(new Error('Playback stalled at ' + v.currentTime)), 4500);
            v.addEventListener('timeupdate', test);
            test();
        })""")
        assert video.evaluate("v => v.videoWidth === 160 && v.videoHeight === 90")
        video.evaluate("v => {v.currentTime = 2.5}")
        video.evaluate("""v => new Promise((resolve, reject) => {
            const test = () => { if (v.currentTime > 2.6) { clearTimeout(timer); v.removeEventListener('timeupdate',test); resolve(true); } };
            const timer = setTimeout(() => reject(new Error('Playback stalled at ' + v.currentTime)), 4500);
            v.addEventListener('timeupdate', test);
            test();
        })""")
        assert set(loads) == {'s1.downet.net'}, loads
        page.locator('#closeModal').click()
        expect(video).to_have_count(0)
        # Server selection and sandboxed embeds with a known test frame.
        page.evaluate("PublicPlayer.open({name:'The Boys', type:'episode', source:'faselhd', url:'https://www.faselhd.si/series/the-boys-76479/season-1/episode-1/'})")
        page.locator('button.publisher-play').click()
        expect(page.frame_locator('iframe.publisher-frame').locator('p')).to_have_text('External player fixture')
        assert 'allow-popups' not in page.locator('iframe.publisher-frame').get_attribute('sandbox')
        assert loads[-1] in ('vidcore.io', 'vidcore.to')
        assert visits == []
        exit_link = page.locator('a.publisher-source')
        expect(exit_link).to_contain_text('Not playing? Open FaselHD')
        episode = exit_link.get_attribute('href')
        exit_link.click()
        page.wait_for_url(episode)
        assert visits == [episode]

        # The player should navigate once to the *catalogue* URL, even if the
        # server URL or file is on another domain. All pages are local fixtures.
        mode = 'failure'
        for source, url in TITLES.items():
            page.goto('https://' + HOST + '/', wait_until='domcontentloaded')
            visits.clear()
            failed_files.clear()
            page.evaluate("item => PublicPlayer.open(item)", {'name':'Fixture','source':source,'url':url,'type':'movie'})
            expect(page.locator('button.publisher-play')).to_be_visible()
            assert visits == []
            page.locator('button.publisher-play').click()
            page.wait_for_url(url)
            assert visits == [url], (source, visits)
            assert bool(failed_files) == (source != 'akwam'), (source, failed_files)
            assert len(context.pages) == 1

        mode = 'offline'
        page.goto('https://' + HOST + '/', wait_until='domcontentloaded')
        visits.clear()
        item = {'name':'Fixture','url':TITLES['akwam'],'source':'akwam','type':'movie'}
        page.evaluate("item => PublicPlayer.open(item)", item)
        expect(page.locator('a.publisher-source')).to_have_attribute('href', item['url'])
        assert visits == []
        page.evaluate("item => { void PublicPlayer.open(item, true); }", item)
        page.wait_for_url(item['url'])
        assert visits == [item['url']]

        mode = 'switch'
        page.goto('https://' + HOST + '/', wait_until='domcontentloaded')
        visits.clear()
        assert page.evaluate("""() => ['https://lazyus.vercel.app/embed', 'https://other.vercel.app/v.mp4',
            'https://vercel.app/', 'https://lazyus.vercel.app./x'].every(h => !PublicDirectory.url(h))""")
        page.evaluate("item => PublicPlayer.open(item, true)", item)
        expect(video).to_be_visible()
        old = video.element_handle()
        page.get_by_role('button', name='Watch 480p', exact=True).click()
        expect(video).to_be_visible()
        old.evaluate("v => v.dispatchEvent(new Event('error'))")
        new = video.element_handle()
        page.locator('#closeModal').click()
        new.evaluate("v => v.dispatchEvent(new Event('error'))")
        expect(video).to_have_count(0)
        assert visits == []

        # The selected edition, launch button and request must agree, even
        # when there are enough editions to switch to the server dropdown.
        mode = 'slow-start'
        page.evaluate("Object.defineProperty(navigator, 'connection', {configurable:true, value:{saveData:true}})")
        page.evaluate("item => PublicPlayer.open(item)", item)
        picker = page.locator('select.publisher-quality')
        expect(picker.locator('option:checked')).to_have_text('Watch 480p')
        expect(page.locator('.publisher-play')).to_have_text('Watch 480p')
        page.locator('.publisher-play').click()
        expect(video).to_have_attribute('src', re.compile(r'q=480$'))
        expect(page.locator('.watch-opening button')).to_have_text('Try 360p')
        page.locator('#closeModal').click()
        page.evaluate("delete navigator.connection")

        # Stay on this site while a slow file opens. Offer another edition.
        page.clock.install()
        page.evaluate("item => PublicPlayer.open(item, true)", item)
        expect(video).to_have_attribute('src', re.compile(r'q=720$'))
        expect(picker.locator('option:checked')).to_have_text('Watch 720p')
        page.wait_for_function("!document.querySelector('video').paused")
        page.clock.fast_forward(600)
        fallback = page.locator('.watch-opening button')
        expect(page.locator('.watch-opening')).to_be_visible()
        expect(fallback).to_be_hidden()
        # Metadata alone is not evidence that a frame is ready.
        video.evaluate("""v => {
            Object.defineProperty(v, 'readyState', {value:1});
            v.dispatchEvent(new Event('loadedmetadata'));
            v.dispatchEvent(new Event('waiting'));
        }""")
        page.clock.fast_forward(5000)
        expect(fallback).to_be_visible()
        expect(fallback).to_have_text('Try 480p')
        play = page.locator('.watch-ui [data-action=play]')
        play.focus()
        page.keyboard.press('ArrowUp')
        expect(fallback).to_be_focused()
        page.keyboard.press('ArrowDown')
        expect(play).to_be_focused()
        if width > 600:
            page.keyboard.press('ArrowUp')
            page.keyboard.press('Enter')
        else:
            fallback.click()
        expect(video).to_have_attribute('src', re.compile(r'q=480$'))
        expect(picker.locator('option:checked')).to_have_text('Watch 480p')
        expect(video).to_have_js_property('videoWidth', 160)
        expect(page.locator('.watch-opening')).to_be_hidden()

        # Switch again mid-lookup, then again before metadata arrives. Both
        # races should retain the paused position and audio settings.
        video.evaluate("v => { v.pause(); v.currentTime = 2.5; v.muted = true; v.volume = .35; v.playbackRate = 1.25; }")
        expect(video).to_have_js_property('seeking', False)
        for label in ('Watch 1080p', 'Watch 720p'):
            picker.select_option(label=label)
            if label == 'Watch 1080p':
                expect(page.locator('.publisher-prompt')).to_be_visible()
            else:
                expect(video).to_have_attribute('src', re.compile(r'q=720$'))
            picker.select_option(label='Watch 480p')
            expect(video).to_have_attribute('src', re.compile(r'q=480$'))
            expect(video).to_have_js_property('videoWidth', 160)
            expect(video).to_have_js_property('seeking', False)
            assert video.evaluate("""v => v.paused && v.muted && v.playbackRate === 1.25 &&
                Math.abs(v.volume - .35) < .01 && Math.abs(v.currentTime - 2.5) < .1"""), label
        page.locator('#closeModal').click()

        # Without intervention, try 480p before 1080p after a slow 720p.
        page.evaluate("item => PublicPlayer.open(item, true)", item)
        expect(video).to_have_attribute('src', re.compile(r'q=720$'))
        page.wait_for_function("!document.querySelector('video').paused")
        expect(page.locator('.watch-opening')).to_be_visible()
        page.clock.fast_forward(31000)
        expect(video).to_have_attribute('src', re.compile(r'q=480$'))
        expect(video).to_have_js_property('videoWidth', 160)
        assert not visits
        page.locator('#closeModal').click()
        for route in held:
            route.abort()
        held.clear()
        # A user pause and an autoplay denial must leave the player open.
        mode = 'stall'
        page.evaluate("""() => {
            const play = HTMLMediaElement.prototype.play;
            HTMLMediaElement.prototype.play = function() {
                HTMLMediaElement.prototype.play = play;
                return Promise.reject(new DOMException('Gesture required', 'NotAllowedError'));
            };
        }""")
        page.evaluate("item => PublicPlayer.open(item, true)", item)
        expect(video).to_be_visible()
        page.clock.fast_forward(16000)
        assert video.evaluate('v => v.paused') and not visits
        video.evaluate("v => { void v.play().catch(() => {}); }")
        page.wait_for_function("!document.querySelector('video').paused")
        video.evaluate('v => v.pause()')
        page.clock.fast_forward(16000)
        assert not visits
        video.evaluate("""v => new Promise(done => {
            v.addEventListener('waiting', () => done(true), {once:true});
            v.play().catch(() => {});
        })""")
        assert held
        page.clock.fast_forward(16000)
        assert not visits
        expect(page.locator('.watch-opening')).to_be_visible()
        page.clock.fast_forward(15000)
        page.wait_for_url(item['url'])
        assert visits == [item['url']]
        for route in held:
            route.abort()
        assert not forbidden, forbidden
        assert not errors, errors
        print(width, 'passed. Browser requests to Vercel or relay endpoints:', len(forbidden))
    except Exception:
        print('Errors:', errors[:4], 'forbidden:',forbidden[:4], 'sample:',page.locator('body').inner_text()[:250])
        raise
    finally:
        context.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        file = Path(temp) / 'fixture.mp4'
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','testsrc2=size=160x90:rate=24',
                        '-t','5','-c:v','libx264','-pix_fmt','yuv420p','-g','24','-movflags','+faststart',str(file)], check=True)
        engine = sys.argv[1] if len(sys.argv) > 1 else 'chromium'
        browser = getattr(pw, engine).launch()
        for width in [1366, 390]:
            check(browser, width, file.read_bytes())
        browser.close()

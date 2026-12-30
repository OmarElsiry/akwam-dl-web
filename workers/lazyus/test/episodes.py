"""Exercise the Pages episode picker, with no traffic to real publishers."""
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

from media import CSP, make_fixtures

DIST = Path(__file__).resolve().parents[1] / 'dist'
SITE = 'https://lazyus.test'
SERIES = {'name':'Dexter: Resurrection', 'type':'series', 'source':'faselhd', 'year':'2025',
          'url':'https://faselhd.online/مسلسل-dexter-resurrection/'}
EMBEDS = ['uqload.is', 'lulustream.com', 'mxdrop.sx', 'dood.yt', 'another.example.org']


def check(browser, base, width, locale):
    errors, requested, media, held = [], [], [], {}
    ctx = browser.new_context(viewport={'width':width, 'height':781 if width == 540 else 800},
                              locale=locale, service_workers='block')
    page = ctx.new_page()
    page.set_default_timeout(7000)
    page.on('pageerror', lambda error: errors.append(str(error)))
    arabic = locale.startswith('ar')
    first = 'الموسم 1 · الحلقة 1' if arabic else 'Season 1 · Episode 1'
    second = 'الموسم 1 · الحلقة 3' if arabic else 'Season 1 · Episode 3'
    episode = 'الحلقة 1' if arabic else 'Episode 1'
    chooser = 'السيرفرات والجودة' if arabic else 'Servers & quality'
    ready = False
    challenge = True
    sources = {
        'akwam': '''<div class="entry-box"><a href="/series/500/dexter-resurrection-1"
            title="Dexter: Resurrection"></a><span class="year">2025</span></div>
            <div class="entry-box"><a href="/series/600/dexter-resurrection-الموسم-الثاني"
            title="Dexter: Resurrection الموسم الثاني"></a><span class="year">2026</span></div>''',
        'sahid4u': '''<div class="Thumb--GridItem"><a href="/مشاهدة-مسلسل-الموسم-الاول-الحلقة-1/"
            title="مشاهدة مسلسل Dexter Resurrection 2025 الموسم الاول الحلقة 1"></a></div>
            <div class="Thumb--GridItem"><a href="/مشاهدة-مسلسل-قديم/"
            title="مسلسل Dexter Resurrection 1980 الموسم الأول الحلقة 1"></a></div>''',
        'wecima': '''<div id="pm-grid"><div class="pm-video-thumb"><a href="/watch.php?vid=dub"
            title="مسلسل Dexter Resurrection 2025 الموسم الأول الحلقة 1 مدبلج"></a></div></div>''',
        'royaldrama': '''<li><a href="/watch.php?vid=old" title="مسلسل Dexter Resurrection 2025 الموسم الأول الحلقة 1"></a></li>'''
    }

    def serve(route):
        req = route.request
        u = urlsplit(req.url)
        path = unquote(u.path)
        if u.hostname == 's1.egybestvid.com':
            media.append(path)
            file = (base / path.lstrip('/')).resolve()
            assert file.is_file() and base in file.parents
            mime = 'application/vnd.apple.mpegurl' if path.endswith('.m3u8') else 'video/mp2t'
            return route.fulfill(path=file, content_type=mime, headers={'Access-Control-Allow-Origin':'*'})
        if u.hostname == 's1.downet.net' or u.hostname == 'mycima-my.com':
            media.append(path)
            if path == '/stalled.mp4':
                held['stalled'] = route
                return
            if path == '/broken.mp4':
                return route.fulfill(status=404, body='Missing video')
            body = (base / ('film.mp4' if path == '/short.mp4' else 'long.mp4')).read_bytes()
            match = re.match(r'bytes=(\d+)-(\d*)',req.headers.get('range',''))
            start = int(match[1]) if match else 0
            end = min(int(match[2])+1, len(body)) if match and match[2] else len(body)
            headers = {'Accept-Ranges':'bytes', 'Access-Control-Allow-Origin':'*'}
            if match:
                headers['Content-Range'] = f'bytes {start}-{end-1}/{len(body)}'
            return route.fulfill(status=206 if match else 200, content_type='video/mp4', body=body[start:end], headers=headers)
        if u.hostname in EMBEDS and req.resource_type == 'document':
            media.append(u.hostname)
            return route.fulfill(status=404, content_type='text/html', body='<h1>Page not found</h1>')
        if u.hostname != 'lazyus.test':
            if req.resource_type in ('media','document'):
                errors.append('Unexpected media or frame ' + u.hostname)
            return route.abort()
        if not path.startswith('/catalogue/'):
            file = (DIST / (path[1:] or 'index.html')).resolve()
            if not file.is_file() or DIST not in file.parents:
                return route.fulfill(status=404)
            return route.fulfill(path=file, headers={'Content-Security-Policy':CSP})
        source, action = path.split('/')[-2:]
        params = parse_qs(u.query)
        url = unquote(params.get('url',[''])[0])
        requested.append((source,action,url))

        def html(markup, **extra):
            return route.fulfill(json={'page':{'html':markup, **extra}})

        if action == 'search':
            if source == 'egydead':
                return route.fulfill(json={'page':{'results':[]}})
            if source in ('sahid4u','royaldrama') and ':' in params['q'][0]:
                return html('')
            if source in ('akwam','wecima','royaldrama') and not ready:
                held[source] = route
                return
            return html(sources.get(source,''))
        if action == 'edition' and source == 'akwam':
            name = 'broken' if '/41/' in url else 'akwam'
            return route.fulfill(json={'page':{'files':[{'url':'https://s1.downet.net/' + name + '.mp4'}]}})
        if action == 'edition' and source == 'egydead':
            return route.fulfill(json={'page':{'files':[{'url':'https://s1.egybestvid.com/levels.m3u8'}]}})
        if action != 'title':
            return route.fulfill(status=503)
        if 'vid=delayed' in url:
            held['delayed'] = route
            return
        if source == 'egydead':
            return route.fulfill(json={'page':{'title':{'id':8888,'name':'Show'},
                'episode':{'videos':[{'src':'https://egybestvid.com/embed-example.html'}]}}})
        if source == 'faselhd':
            if 'الحلقة-1' in url:
                missing = 'https://vidara.to/e/example12345'
                return html(f'<div data-watch-player><iframe src="{missing}"></iframe></div>',
                            removedPlayers=[missing], players=['https://' + h + '/e/example12345' for h in EMBEDS] +
                            ['https://uqload.is/e/example12345', 'http://bad.example/unsafe', 'javascript:bad()'])
            if 'الحلقة-3' in url:
                return html('<div id="player"><video src="https://s1.downet.net/three.mp4" label="720p"></video></div>')
            return html('''<div id="season-1">
                <a href="/مسلسل-الموسم-1-الحلقة-1/">الحلقة 1</a>
                <a href="/مسلسل-الموسم-1-الحلقة-3/">الحلقة 3</a></div>
                <div id="season-2"><a href="/مسلسل-الموسم-2-الحلقة-1/">الحلقة 1</a></div>''')
        if source == 'akwam':
            if '/series/500/' in url:
                return html('<a href="/episode/101/test/الحلقة-1">الحلقة 1</a>')
            return html('''<a href="#tab-4">480p</a><div id="tab-4">
                    <a href="/watch/41/101/file">Watch</a><a href="/download/41/101/file">244 MB</a></div>
                <a href="#tab-7">720p</a><div id="tab-7">
                    <a href="/watch/71/101/file">Watch</a><a href="/download/71/101/file">٤٢٠٫٣ MB</a></div>
                <a href="/download/91/101/file" data-quality="١٠٨٠" data-size="793.1 MB">Download</a>
                <a href="/watch/99/333/unrelated">2160p</a>''')
        if source == 'sahid4u':
            return html('''<ul class="WatchServersList"><li data-watch="https://mycima-my.com/?edn_player=old">Wrapper</li></ul>
                <div class="download-links"><a href="https://mycima-my.com/?secure_stream=example">Download 720p</a></div>''')
        if source == 'wecima':
            return html('<div id="player"><video src="https://s1.downet.net/dub.mp4" label="360p"></video></div>')
        if source == 'royaldrama':
            if challenge:
                return route.fulfill(status=503)
            return html('<div id="player"><video src="https://s1.downet.net/short.mp4" label="1080p" data-size="1.2 GB"></video></div>')
        return route.fulfill(status=503)

    def capture(name):
        folder = os.getenv('LAZYUS_SCREENSHOTS')
        if folder:
            page.screenshot(path=Path(folder) / f'{name}-{width}-{locale}.png')
        assert page.locator('#modalList').evaluate('e => e.scrollWidth <= e.clientWidth + 1')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')

    def playing(provider, position=.05):
        page.wait_for_function("""([s,t]) => {
            const v = document.querySelector('#modalList video');
            return state.activeItem.source === s && v?.currentTime > t && v.videoWidth > 0 && !v.paused;
        }""", arg=[provider,position])

    ctx.route('**/*',serve)
    page.goto(SITE + '/?view=series', wait_until='domcontentloaded')
    page.evaluate('item => SeriesGuide.browse(item)', SERIES)
    rows = page.locator('.guide-episode')
    expect(rows).to_have_count(2)
    expect(rows.first).to_have_accessible_name(episode)
    expect(page.locator('.guide-head button')).to_have_count(0)
    expect(page.locator('.guide-list ~ .guide-catalogues')).to_be_visible()
    expect(page.locator('.episode-provider')).to_have_count(0)
    rows.first.click()
    expect(page.locator('.episode-heading')).to_contain_text(chooser)
    chapter = page.locator('.guide-chapter')
    expect(chapter).to_have_text(first)
    providers = page.locator('.episode-provider')
    choices = page.locator('.guide-choices .list-item')
    fasel = page.locator('.episode-provider[data-source=faselhd] .episode-option')
    expect(fasel).to_have_count(5)
    assert not media
    fasel.first.focus()
    # Late sources become choices in the guide and never enter the open player.
    held.pop('akwam').fulfill(json={'page':{'html':sources['akwam']}})
    held.pop('wecima').fulfill(json={'page':{'html':sources['wecima']}})
    expect(providers).to_have_count(1)
    expect(fasel.first).to_be_focused()
    expect(choices).to_have_count(0)
    expect(page.locator('.guide-navigation select')).to_have_count(0)
    page.locator('#modalBackBtn').click()
    expect(rows.first).to_be_focused()
    expect(choices).to_have_count(4)
    expect(choices.filter(has_text='Wecima')).to_contain_text('مدبلج' if arabic else 'Dubbed')
    expect(providers).to_have_count(0)
    capture('guide')
    assert not any('قديم' in url or '/series/600/' in url for _,_,url in requested)

    choices.filter(has_text='Akwam').click()
    akwam = page.locator('.episode-provider[data-source=akwam] .episode-option')
    auto = page.locator('.episode-auto')
    expect(providers).to_have_count(1)
    expect(akwam).to_have_count(3)
    expect(akwam.nth(1)).to_contain_text('720p · 420.3 MB')
    expect(akwam.last).to_contain_text('1080p · 793.1 MB')
    expect(auto).to_contain_text('480p · 244 MB')
    assert not media
    capture('pick')
    # An automatic retry stays within the selected provider.
    auto.press('Enter')
    playing('akwam')
    expect(page.locator('.watch-ui [data-action="play"]')).to_be_focused()
    expect(akwam.first).to_have_class(re.compile(r'\bfailed\b'))
    expect(akwam.nth(1).locator('.episode-outcome')).not_to_be_empty()
    assert '/broken.mp4' in media and '/dub.mp4' not in media and not set(media) & set(EMBEDS)
    video = page.locator('video.publisher-frame')
    original = video.element_handle()
    ready = True
    for name in list(held):
        held.pop(name).fulfill(json={'page':{'html':sources[name]}})
    expect(page.locator('.episode-status')).to_be_empty()
    assert original.evaluate('v => v.isConnected')
    expect(providers).to_have_count(1)
    assert page.evaluate('shareFields(state.activeItem).s') == 'akwam'
    capture('playing')
    # Switching quality of the same source keeps the position and pause state.
    video.evaluate('v => {v.pause(); v.currentTime=33; v.playbackRate=1.25}')
    expect(video).to_have_js_property('seeking',False)
    akwam.last.click()
    page.wait_for_function("""() => {
        const v=document.querySelector('video.publisher-frame');
        return state.activeItem.source==='akwam' && v?.currentTime >= 32.9 && v.readyState>=2
    }""")
    assert video.evaluate('v => v.paused && v.currentTime < 33.1 && v.playbackRate === 1.25')
    assert page.evaluate('shareFields(state.activeItem).u').find('/episode/101/') > 0
    expect(page.locator('.publisher-source')).to_have_attribute('href',re.compile('/episode/101/'))
    assert not original.evaluate('v => v.isConnected')
    # A manual failure offers a retry and leaves the other choices usable.
    akwam.first.press('Enter')
    expect(page.locator('.publisher-failed')).to_be_visible()
    expect(page.locator('.publisher-failed button')).to_be_focused()
    expect(video).to_have_count(0)
    assert page.evaluate('state.activeItem.source') == 'akwam'
    expect(auto).to_be_hidden()
    capture('failed')
    page.locator('.episode-next').click()
    playing('akwam')
    # The next episode is unavailable on Akwam. Return to its guide row.
    page.locator('.guide-navigation button').last.click()
    expect(rows.last).to_be_focused()
    expect(providers).to_have_count(0)
    expect(video).to_have_count(0)

    rows.first.click()
    expect(choices).to_have_count(5)
    choices.filter(has_text='Royal Drama').click()
    royal = page.locator('.episode-provider[data-source=royaldrama]')
    retry = royal.locator('.episode-options button')
    expect(retry).to_be_visible()
    challenge = False
    retry.click()
    short = royal.locator('.episode-option')
    expect(short).to_have_text('1080p · 1.2 GB')
    short.click()
    playing('royaldrama')
    assert video.evaluate('v => v.duration === 6 && v.currentTime < 2')
    page.locator('#modalBackBtn').click()
    choices.filter(has_text='FaselHD').click()
    fasel.first.click()
    expect(page.frame_locator('.publisher-frame').locator('h1')).to_have_text('Page not found')
    expect(fasel.first.locator('.episode-outcome')).to_be_empty()
    assert 'allow-popups' not in page.locator('iframe.publisher-frame').get_attribute('sandbox')
    expect(page.locator('.episode-next')).to_be_visible()
    expect(page.locator('.episode-next')).to_be_focused()
    capture('external')
    expect(providers).to_have_count(1)
    assert list(filter(lambda url: url in EMBEDS, media)) == ['uqload.is']
    # A detectable frame failure advances within the selected episode source.
    page.locator('iframe.publisher-frame').dispatch_event('error')
    expect(page.locator('iframe.publisher-frame')).to_have_attribute(
        'src', 'https://lulustream.com/e/example12345')
    expect(fasel.first).to_have_class(re.compile(r'\bfailed\b'))
    expect(providers).to_have_count(1)
    page.locator('.guide-navigation button').last.click()
    expect(chapter).to_have_text(second)
    expect(page.locator('.episode-option')).to_have_count(1)
    expect(page.locator('iframe.publisher-frame,video.publisher-frame')).to_have_count(0)
    page.locator('.episode-option').click()
    playing('faselhd')
    assert video.evaluate('v => v.currentTime < 5')
    page.locator('#modalBackBtn').click()
    expect(rows.last).to_be_focused()
    expect(page.locator('video.publisher-frame,iframe.publisher-frame')).to_have_count(0)
    page.keyboard.press('Escape')
    if width == 540:
        # Links to hosts that refuse the sandbox stay outside both the
        # built-in player and the automatic recovery queue.
        page.evaluate("""() => {
            const item = {source:'wecima', type:'episode', name:'External only',
                url:'https://mywecima1.boats/watch.php?vid=outside'};
            const picker = PublicPlayer.episode(item);
            const data = {servers:[{name:'Host 720p', size:'600 MB', url:'https://voe.sx/e/example'}], downloads:[]};
            picker.update(item, data, false);
        }""")
        expect(auto).to_be_hidden()
        separate = page.locator('.episode-options a')
        expect(separate).to_contain_text('voe.sx · 720p · 600 MB')
        expect(separate).to_have_attribute('target','_blank')
        expect(separate).to_have_attribute('rel','noopener noreferrer')
        expect(page.locator('.episode-option,iframe.publisher-frame')).to_have_count(0)
        page.locator('#closeModal').click()
        # Show the list of HLS variants using just the master playlist.
        # No variant or media segment may load until the viewer starts it.
        before = len(media)
        page.evaluate("""() => {
            const item = {source:'egydead', type:'episode', name:'HLS',
                url:'https://egydead.ca/titles/8888/show/season/1/episode/1'};
            PublicPlayer.episode(item).update(item, undefined, false);
        }""")
        expect(page.locator('.episode-option')).to_have_text('HLS · 480p / 90p / 54p')
        assert media[before:] == ['/levels.m3u8']
        auto.click()
        playing('egydead')
        assert any(name.endswith('.ts') for name in media[before:])
        page.locator('#closeModal').click()
        # A response from the previous episode must never update a new one.
        page.evaluate("""() => {
            const first = {source:'wecima', type:'episode', name:'Delayed',
                url:'https://mywecima1.boats/watch.php?vid=delayed'};
            const picker = PublicPlayer.episode(first);
            picker.update(first, undefined, false);
        }""")
        expect(page.locator('.episode-provider[data-source=wecima]')).to_be_visible()
        page.locator('#closeModal').click()
        expect(page.locator('.episode-player')).to_have_count(0)
        # Repeated download progress without a decodable frame cannot keep
        # this player open forever. Another direct version must beat any iframe.
        page.clock.install()
        page.evaluate("""() => {
            const item = {source:'sahid4u', type:'episode', name:'Slow', url:'https://shahid4u.fans/مسلسل-show/'};
            const data = {servers:[
                {name:'480p', url:'https://s1.downet.net/stalled.mp4'},
                {name:'External', url:'https://uqload.is/e/example12345'},
                {name:'720p', url:'https://s1.downet.net/recovered.mp4'}
            ], downloads:[]};
            PublicPlayer.episode(item).update(item, data, false);
        }""")
        held.pop('delayed').fulfill(json={'page':{'html':'<div id="player"><video src="https://s1.downet.net/old.mp4"></video></div>'}})
        auto.click()
        expect(video).to_have_js_property('paused', False)
        expect(video).to_have_js_property('readyState', 0)
        page.clock.fast_forward(20000)
        video.dispatch_event('progress')
        video.dispatch_event('waiting')
        page.clock.fast_forward(11000)
        expect(page.locator('.episode-option').first).to_have_class(re.compile(r'\bfailed\b'))
        playing('sahid4u')
        assert video.evaluate("v => v.src.endsWith('/recovered.mp4')")
        assert '/old.mp4' not in media and media.count('uqload.is') == 1
        page.locator('#closeModal').click()
        held.pop('stalled').abort()
        expect(page.locator('.episode-player')).to_have_count(0)
    assert not errors, errors
    ctx.close()
    print(width, locale, 'Episode players, metadata, direct recovery, embeds, position and navigation passed.', flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        base = Path(tmp)
        make_fixtures(base)
        browser = getattr(pw, sys.argv[1] if len(sys.argv)>1 else 'chromium').launch()
        for width, locale in [(375,'en-GB'),(320,'ar-EG'),(540,'en-GB'),(768,'ar-EG'),(1440,'en-GB')]:
            check(browser,base,width,locale)
        browser.close()

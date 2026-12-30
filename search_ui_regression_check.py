"""Offline browser checks. Install Chromium with playwright install chromium."""
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright, expect


def verify_akwam_link(page):
    title = 'https://akwam.ss/movie/1234/' + 'long-title-' * 14 + 'movie'
    pages = []

    def catalogue(route):
        url = parse_qs(urlsplit(route.request.url).query)['url'][0]
        pages.append(url)
        if url.endswith('/movie/1'):
            return route.fulfill(body="""<a href="/link/812">File</a>""")
        return route.fulfill(body=f"""
            <link rel="canonical" href="{title}">
            <div class="row"><h1 class="entry-title">Example Movie</h1>السنة : 2023</div>
            <a class="tab" href="#tab-123"><strong>720p</strong></a>
            <div id="tab-123" class="tab-content quality"><div>
              <a class="link-show" href="/watch/70/1234/movie">Watch</a>
              <a class="link-download" href="/download/70/1234/movie"><span class="mr-auto">1.3 GB</span></a>
            </div><a class="link-torrent" href="/download/71/1234/movie">Torrent</a></div>
            <a href="#tab-4">480p</a><div id="tab-4"><a href="/watch/40/1234/movie">Watch</a></div>
            <a href="#tab-5">1080p</a><div id="tab-5"><a href="https://outside.example/download/55">Ad</a></div>
        """)

    page.route('**/api/cors-proxy?*', catalogue)
    page.route('**/api/qualities', lambda route: route.fulfill(status=502, json={}))
    page.locator('#searchInput').fill(title + '?ref=example#trailer')
    page.locator('#searchInput').press('Enter')
    expect(page.locator('#resultsTitle')).to_have_text('Akwam title')
    card = page.locator('#resultsGrid .result-item')
    expect(card).to_contain_text('Example Movie')
    expect(card).to_contain_text('2023')
    expect(page.locator('#sourceToggle')).to_contain_text('Akwam')
    card.click()
    expect(page.locator('.quality-play')).to_have_count(2)
    expect(page.locator('.quality-play').first).to_contain_text('1.3 GB')
    assert pages == [title, title]
    rows = page.evaluate("url => AkwamWorker.getQualities(url)", title)
    assert rows[0]['link_id'] == 'https://akwam.ss/download/70/1234/movie'
    assert rows[1]['link_id'] == 'https://akwam.ss/watch/40/1234/movie'
    old = page.evaluate("() => AkwamWorker.getQualities('https://akwam.ss/movie/1')")
    assert old[0]['quality'] == 'Original'
    for link in ('https://akwam.ss.example/movie/1', 'https://akwam.ss@other.example/movie/42',
                 'https://akwam.ss/download/4', 'https://akwam.ss/episode/abc'):
        assert not page.evaluate('url => AkwamWorker.titleLink(url)', link)
    page.keyboard.press('Escape')


def verify_fasel_failover(page):
    title = 'https://faselhd.online/fixture/'
    order = page.evaluate("""url => playableServers({servers: [
        'https://vidara.to/e/abc123abcd45',
        'https://streamwish.fun/e/abc123abcd45',
        'https://www.faselhd.si/series/example-123/season-2/episode-6/',
        'https://uqload.is/embed-sample.html'
    ]}, url).map(server => new URL(server.url).hostname)""", title)
    assert order == ['uqload.is', 'www.faselhd.si', 'streamwish.fun', 'vidara.to']
    assert page.evaluate("() => catalogueLink('https://www.faselhd.si/movie/example-123/').source") == 'faselhd'
    assert not page.evaluate("() => catalogueLink('https://www.faselhd.si.other.example/movie/example-123/')")
    assert not page.evaluate("() => isFaselPlayer('https://www.faselhd.si/watch/example-123/?other=1')")
    requests = []
    pending = []

    def fail(route):
        requests.append(route.request.post_data_json)
        route.fulfill(status=502, json={})

    def open_player(kind='movie'):
        page.evaluate("""([url, type]) => {
            openModal('Fixture');
            renderWatchPanel('faselhd', {url, type, name:'Fixture'}, {
                type, title:'Fixture', year:'2024', server_status:'available',
                servers:[{name:'Primary',url:'https://uqload.is/embed-sample.html'},
                         {name:'Host page',url:'https://voe.sx/e/expired'},
                         {name:'Manual',url:'https://otherhost.example/embed'}]
            });
        }""", [title, kind])

    page.route('**/api/resolve-embed', fail)
    page.route('**/api/faselhd/alternate', pending.append)
    for kind, watch in [('movie', 'https://www.faselhd.si/watch/example-123/'),
                        ('episode', 'https://www.faselhd.si/series/example-123/season-2/episode-6/')]:
        requests.clear()
        open_player(kind)
        expect(page.locator('#faselhdFrame')).to_have_attribute('src', 'https://otherhost.example/embed')
        assert not pending
        assert [r['url'] for r in requests] == ['https://uqload.is/embed-sample.html', 'https://voe.sx/e/expired']
        assert all(r['referer'] == title for r in requests)
        expect(page.get_by_role('button', name='Manual')).to_have_attribute('aria-pressed', 'true')
        path = page.locator('.embed-frame-wrap').evaluate("e=>e._titleDownload")
        assert path.startswith('/api/download/title/faselhd?')
        expect(page.get_by_role('button', name='EgyDead · backup')).to_have_count(0)
        link = page.evaluate("""([kind, page]) => {
            if (!isFaselPlayer(page)) throw new Error('Unsupported FaselHD listing');
            return Downloads.fileLink('/api/download/faselhd/' + kind + '?' + new URLSearchParams({page}), 'File', 720);
        }""", [kind, watch])
        assert parse_qs(urlsplit(link).query) == {'page': [watch], 'height': ['720'], 'filename': ['File']}
        page.keyboard.press('Escape')
    # A normal iframe can start immediately with no cross-catalogue lookup.
    page.evaluate("""url => {
        openModal('Movie');
        renderWatchPanel('faselhd', {url, type:'movie'}, {type:'movie', year:'2024', server_status:'available',
            servers:[{url:'https://otherhost.example/embed'}]});
    }""", title)
    expect(page.locator('#faselhdFrame')).to_have_attribute('src', 'https://otherhost.example/embed')
    assert not pending
    page.keyboard.press('Escape')
    page.unroute('**/api/resolve-embed', fail)
    page.unroute('**/api/faselhd/alternate')


def run():
    root = Path(__file__).parent
    errors = []
    pending = []
    loading_player = []
    waiting_for_video = []
    featured = {'name': 'Dune Part Two', 'year': '2024', 'type': 'movie',
                'url': 'https://egydead.ca/titles/1303/dune-part-two'}
    featured_results = [dict(featured, year='1984')]
    featured_embed = 'https://egybestvid.com/embed-fixture.html'
    featured_mode = 'error'
    featured_requests = []
    held_requests = []
    long_link = 'https://egydead.ca/titles/74/' + 'long-series-' * 14 + 'example'
    episode_link = long_link + '/season/2/episode/35'
    episode_requests = []

    def respond(route):
        url = urlsplit(route.request.url)
        if url.hostname == 'otherhost.example':
            return route.fulfill(content_type='text/html', body='<button>Play</button>')
        if url.hostname == 'slow-player.example':
            loading_player.append(route)
            return
        if url.hostname in ('images.metahub.space', 'img-akwam.dl365s.com'):
            return route.fulfill(path=root / 'artwork/227-poster.jpg')
        if url.hostname != 'app.test' or url.path.startswith('/static/'):
            return route.abort()
        if not url.path.startswith('/api/'):
            return route.fulfill(path=root / (url.path[1:] or 'index.html'))
        if url.path.startswith('/api/discover/'):
            return route.fulfill(status=503, json={})
        params = parse_qs(url.query)
        if url.path.startswith('/api/download-options/'):
            source = url.path.rsplit('/', 1)[1]
            return route.fulfill(json={'qualities': [
                {'quality': '720p', 'url': f'/api/download/title/{source}?quality=720p'}
            ]})
        if url.path == '/api/egydead/search' and params.get('q') == ['dune part two']:
            featured_requests.append('search')
            if featured_mode == 'slow-search':
                held_requests.append(route)
                return
            return route.fulfill(json={'results': featured_results})
        if url.path == '/api/egydead/watch' and featured['url'] in route.request.post_data:
            featured_requests.append('watch')
            return route.fulfill(json={
                'title': 'Dune' if featured_mode == 'wrong-title' else featured['name'],
                'servers': [{'name': 'Video', 'url': featured_embed}]
            })
        if url.path == '/api/resolve-embed' and featured_embed in route.request.post_data:
            featured_requests.append('resolve')
            if featured_mode == 'stuck':
                return route.fulfill(json={'proxy_url': '/api/stuck.mp4', 'ext': 'mp4'})
            return route.fulfill(status=502, json={})
        if url.path == '/api/stuck.mp4':
            held_requests.append(route)
            return
        if params.get('q') == [episode_link]:
            return route.fulfill(json={'results': [
                {'name': 'حلم أشرف · Season 2 · Episode 35', 'type': 'episode', 'year': '2025',
                 'url': episode_link}
            ]})
        if params.get('q') == [long_link]:
            assert url.path == '/api/egydead/search'
            return route.fulfill(json={'results': [
                {'name': 'Long series', 'type': 'series', 'url': long_link}
            ]})
        if url.path == '/api/egydead/seasons' and long_link in route.request.post_data:
            def season(n):
                return {'name': f'Season {n}', 'season_number': n, 'url': f'{long_link}/season/{n}'}
            if params.get('offset') == ['6']:
                return route.fulfill(json={'seasons': [season(1), season(2)]})
            return route.fulfill(json={'seasons': [season(2), season(3)], 'next_offset': 6})
        if url.path == '/api/egydead/episodes' and long_link in route.request.post_data:
            def episode(n):
                return {'name': f'Episode {n}', 'episode': n, 'url': f'{long_link}/season/1/episode/{n}'}
            if params.get('offset') == ['6']:
                episode_requests.append(route)
                if len(episode_requests) == 1:
                    return route.fulfill(status=502, json={'detail': 'temporary failure'})
                if len(episode_requests) == 3:
                    return
                return route.fulfill(json={'episodes': [episode(36), episode(37), episode(38)]})
            return route.fulfill(json={'episodes': [episode(n) for n in range(1, 37)], 'next_offset': 6})
        if params.get('q') == ['Saved search']:
            return route.fulfill(json={'results': [
                {'name': 'Example', 'type': 'movie', 'catalogue_date': '2026-12-20',
                 'url': 'https://egydead.ca/titles/12/example'}
            ]})
        if params.get('q') == ['Same season']:
            base = 'https://myweecima.boats/watch.php?vid='
            return route.fulfill(json={'results': [
                {'name': 'مسلسل Example الموسم الثاني', 'type': 'series', 'url': base + 'season'},
                *[{'name': f'مسلسل Example الموسم الثاني الحلقة {n}', 'type': 'episode',
                   'url': base + str(n)} for n in (2, 1)]
            ]})
        if url.path == '/api/wecima/series' and 'vid=season' in route.request.post_data:
            return route.fulfill(status=502, json={'detail': 'unavailable'})
        if params.get('q') == ['Season test']:
            source = url.path.split('/')[-2]
            if source == 'api' and params['type'][0] == 'movie':
                return route.fulfill(json={'results': []})
            return route.fulfill(json={'results': [
                {'name': 'Season test', 'type': 'series', 'url': 'https://example.org/season-test'}
            ]})
        episodes = [{'name': f'Episode {n}', 'episode': n, 'url': f'https://example.org/episode/{n}',
                     'post_id': 80 + n} for n in range(1, 4)]
        if url.path.endswith('/seasons') or url.path in ['/api/faselhd/series/season-test', '/api/wecima/series']:
            return route.fulfill(json={'seasons': [
                {'name': 'Season 1', 'season_number': 1, 'url': 'https://example.org/season/1', 'episodes': episodes}
            ]})
        if url.path.endswith('/episodes'):
            return route.fulfill(json={'episodes': episodes})
        if (url.path.endswith('/watch') or url.path.startswith('/api/faselhd/post/8') or
                (url.path == '/api/wecima/detail' and '/episode/' in route.request.post_data)):
            return route.fulfill(json={'servers': [{'name': 'Video', 'url': 'https://otherhost.example/embed'}]})
        if params.get('q') == ['slow']:
            pending.append(route)
            return
        if url.path.endswith('/home'):
            return route.fulfill(json={'items': []})
        if url.path == '/api/qualities':
            if featured_mode == 'no-qualities':
                return route.fulfill(status=502, json={})
            return route.fulfill(json={'qualities': [
                {'quality': q, 'download_url': f'https://akwam.ss/download/1/{q}', 'size': '10 MB'}
                for q in ('720p', '480p')
            ]})
        if url.path == '/api/resolve':
            return route.fulfill(json={'url': 'https://s1.dl365s.com/stream.mp4'})
        if url.path == '/api/akwam-stream':
            if featured_mode == 'broken-mp4':
                return route.fulfill(status=500, body='error')
            waiting_for_video.append(route)
            return
        if params.get('q') == ['Unavailable & more'] and 'egydead' in url.path:
            return route.fulfill(status=502, json={'detail': 'unavailable'})
        if params.get('q') == ['partial'] and 'wecima' in url.path:
            return route.fulfill(status=503, json={'detail': 'offline'})
        if params.get('q') == ['Dune'] and 'egydead' in url.path:
            return route.fulfill(json={'results': [
                {'url': 'https://tv11.egydead.live/dune-other/', 'type': 'movie', 'name': 'Dune (1984)',
                 'catalogue_only': True, 'announcement_url': 'https://t.me/egydead2/123'}
            ]})
        if params.get('q') == ['Interstellar'] and 'wecima' in url.path:
            return route.fulfill(status=502, json={'detail': 'unavailable'})
        if params.get('q') == ['royal episodes'] or url.path == '/api/royaldrama/detail':
            episodes = [
                {'name': f'مسلسل مثال الحلقة {n}', 'type': 'episode', 'url': f'https://example.org/episode/{n}'}
                for n in range(30, 0, -1)
            ]
            if url.path == '/api/royaldrama/detail':
                if params.get('url') == ['https://example.org/episode/5']:
                    return route.fulfill(json={'episodes': episodes, 'type': 'episode', 'servers': [
                        {'name': f'Mirror {i}', 'url': f'https://otherhost.example/embed/{i}'} for i in range(1, 14)
                    ], 'downloads': [f'https://otherhost.example/download/{i}' for i in range(8)]})
                return route.fulfill(json={'episodes': episodes, 'type': 'episode', 'servers': [
                    {'name': 'Voe', 'url': 'https://voe.sx/e/mock'},
                    {'name': 'Retired', 'url': 'https://strmup.cc/e/old'},
                    {'name': 'Working host', 'url': 'https://otherhost.example/embed'}
                ]})
            return route.fulfill(json={'results': episodes[:10] if 'royaldrama' in url.path else []})
        if params.get('q') == ['groups']:
            if 'sahid4u' in url.path:
                return route.fulfill(json={'results': [
                    {'name': 'فيلم Sample: The Return 2024 مترجم', 'type': 'movie', 'url': 'https://example.org/film'},
                    *[{'name': f'Show الموسم الاول الحلقة {n}', 'type': 'episode',
                       'url': f'https://shfu.cam/episode-fixture-e{n}/'} for n in (10, 2, 1)]
                ]})
            if 'faselhd' in url.path:
                return route.fulfill(json={'results': [
                    {'name': 'Sample – The Return', 'year': '2024', 'type': 'movie', 'post_id': 7,
                     'url': 'https://faselhd.online/movie/sample'}
                ]})
            return route.fulfill(json={'results': []})
        if url.path == '/api/faselhd/post/7':
            return route.fulfill(json={'servers': [{'name': 'Host', 'url': 'https://slow-player.example/embed'}]})
        if not url.path.endswith('/search'):
            return route.fulfill(status=502, json={})
        source = url.path.split('/')[-2]
        name = params['type'][0] if source == 'api' else source
        item = {'name': name, 'url': 'https://example.org/' + name, 'type': 'movie'}
        route.fulfill(json={'results': [item, item]})

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/*', respond)
        page.add_init_script("localStorage.setItem('vortexFavorites', 'broken')")
        page.goto('http://app.test/')
        for width in [320, 390, 640, 768, 1120, 1440]:
            page.set_viewport_size({'width': width, 'height': 800})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
        page.wait_for_function("document.querySelector('.backdrop img')?.naturalWidth > 0")
        page.locator('.steps [title="Dune: Part Two"]').click()
        page.get_by_role('button', name='Next featured movie').click()
        expect(page.locator('.film-logo')).to_have_attribute('alt', 'The Batman')
        page.get_by_role('button', name='Previous featured movie').click()
        expect(page.locator('.film-logo')).to_have_attribute('alt', 'Dune: Part Two')
        page.locator('#navigation [data-view=series]').click()
        expect(page.locator('.pick')).to_have_count(12)
        page.locator('#navigation [data-view=movies]').click()
        expect(page.locator('.pick')).to_have_count(22)
        page.locator('#navigation [data-view=home]').click()
        field = page.locator('#searchInput')
        cards = page.locator('.result-item')
        field.fill('فيلم & movie')
        field.press('Enter')
        expect(cards).to_have_count(7)
        page.locator('.fav-toggle').first.click()
        expect(page.locator('.fav-toggle.active')).to_have_count(1)
        expect(page.locator('.fav-toggle.active')).to_be_focused()
        library = page.locator('#favoritesBtn')
        library.click()
        filter_field = page.locator('#libraryFilter')
        filter_field.fill('no matching title')
        expect(page.locator('#favoritesList')).to_contain_text('No saved titles match')
        filter_field.fill('')
        expect(page.locator('.drawer-item')).to_have_count(1)
        page.locator('#favoritesList .fav-toggle').click()
        expect(filter_field).to_be_hidden()
        expect(page.locator('#closeDrawer')).to_be_focused()
        expect(page.locator('#resultsGrid .fav-toggle.active')).to_have_count(0)
        page.keyboard.press('Escape')
        expect(library).to_be_focused()
        expect(page.get_by_role('button', name='Open series series').locator('.type-badge')).to_have_text('series')
        field.fill('partial')
        field.press('Enter')
        expect(cards).to_have_count(6)
        expect(page.locator('#searchStatus a')).to_have_attribute('href', 'https://mywecima1.boats/search.php?keywords=partial')
        page.locator('#sourceToggle').click()
        page.locator('#providerEgydead').click()
        field.fill('slow')
        with page.expect_request('**/api/egydead/search?q=slow'):
            field.press('Enter')
        page.locator('#sourceToggle').click()
        page.locator('#providerWecima').click()
        field.fill('second')
        field.press('Enter')
        expect(cards).to_have_count(1)
        with page.expect_response('**/api/egydead/search?q=slow'):
            pending[0].fulfill(json={'results': []})
        expect(cards).to_contain_text('wecima')
        cards.click()
        expect(page.locator('#modalList')).to_contain_text('Could not load')
        page.keyboard.press('Escape')
        expect(page.locator('#overlay')).to_be_hidden()
        field.fill('Same season')
        field.press('Enter')
        expect(cards).to_have_count(1)
        expect(cards).to_contain_text('Example')
        expect(cards.locator('.poster')).to_have_css('aspect-ratio', '16 / 9')
        cards.click()
        expect(page.locator('.episode-item')).to_have_count(2)
        expect(page.locator('.episode-item').first).to_contain_text('الحلقة 1')
        page.keyboard.press('Escape')
        field.fill('Interstellar')
        field.press('Enter')
        expect(cards).to_contain_text('Listing only')
        expect(cards.locator('.poster')).to_have_css('aspect-ratio', '2 / 3')
        cards.click()
        expect(page.get_by_role('link', name='Open Wecima')).to_have_attribute(
            'href', 'https://wecima.tips/watch/interstellar-2014-movie')
        expect(page.get_by_role('button', name='Watch on Akwam')).to_be_visible()
        page.keyboard.press('Escape')
        field.fill('groups')
        page.locator('#sourceToggle').click()
        page.locator('#providerAll').click()
        expect(cards).to_have_count(2)
        expect(cards.filter(has_text='Sample')).to_contain_text('2 sources')
        cards.filter(has_text='3 episodes').click()
        expect(page.locator('.choice .list-item')).to_have_text(['Episode 1', 'Episode 2', 'Episode 10'])
        page.get_by_role('button', name='Episode 1', exact=True).click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 1')
        expect(page.get_by_role('link', name='Open shfu.cam')).to_have_attribute(
            'href', 'https://shfu.cam/episode-fixture-e1/')
        page.locator('.episode-nav button').last.click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 2')
        page.locator('#modalBackBtn').click()
        expect(page.locator('.choice')).to_have_count(3)
        page.keyboard.press('Escape')
        cards.filter(has_text='Sample').click()
        with page.expect_request('https://slow-player.example/embed'):
            page.locator('.choice .list-item').filter(has_text='FaselHD').click()
        # Playback can begin before a third-party frame fires its load event.
        frame = page.locator('.embed-frame-stage iframe')
        expect(frame).to_be_visible()
        assert frame.evaluate('''frame => {
            const rect = frame.getBoundingClientRect();
            return document.elementFromPoint(rect.x + rect.width/2, rect.y + rect.height/2) === frame;
        }''')
        loading_player.pop().fulfill(content_type='text/html', body='<button>Play</button>')
        page.frame_locator('.embed-frame-stage iframe').get_by_role('button').click()
        page.locator('#modalBackBtn').click()
        expect(page.locator('.choice')).to_have_count(2)
        page.keyboard.press('Escape')
        page.set_viewport_size({'width': 390, 'height': 844})
        field.fill('royal episodes')
        field.press('Enter')
        expect(cards).to_have_count(1)
        cards.click()
        expect(page.locator('.choice')).to_have_count(30)
        page.locator('.episode-filter-input').fill('4')
        expect(page.locator('.choice:visible')).to_have_count(3)
        page.get_by_role('button', name='Episode 4', exact=True).click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 4')
        fallback = page.locator('.host-recovery')
        expect(fallback.locator('a')).to_have_attribute('href', 'https://voe.sx/e/mock')
        expect(fallback.locator('a')).to_have_attribute('rel', 'noopener noreferrer')
        expect(page.locator('.server-row .server-btn')).to_have_count(2)
        page.locator('.player-resolve-btn').click()
        expect(fallback.locator('a')).to_be_visible()
        fallback.get_by_role('button', name='Try next server').click()
        expect(fallback).to_have_count(0)
        expect(frame).to_be_visible()
        expect(frame).to_have_attribute('sandbox', 'allow-scripts allow-same-origin allow-presentation')
        expect(frame).to_have_attribute('src', 'https://otherhost.example/embed')
        page.frame_locator('.embed-frame-stage iframe').get_by_role('button').click()
        page.locator('.episode-nav').get_by_text('Next').click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 5')
        picker = page.get_by_role('combobox', name='Server', exact=True)
        expect(picker).to_be_visible()
        expect(picker.locator('option')).to_have_count(13)
        picker.select_option(label='Mirror 13')
        expect(frame).to_have_attribute('src', 'https://otherhost.example/embed/13')
        with page.expect_request('**/api/resolve-embed') as resolve:
            page.get_by_role('button', name='Play direct').click()
        assert resolve.value.post_data_json == {
            'url': 'https://otherhost.example/embed/13', 'referer': 'https://example.org/episode/5'
        }
        page.get_by_role('button', name='Next server').click()
        expect(picker).to_have_value('0')
        expect(frame).to_have_attribute('src', 'https://otherhost.example/embed/1')
        expect(page.locator('.player-open-link')).to_have_attribute('href', 'https://otherhost.example/embed/1')
        expect(page.locator('.file-save')).to_be_hidden()
        page.locator('details.downloads-section summary').click()
        expect(page.get_by_role('button', name='Download 720p', exact=True)).to_be_visible()
        expect(page.locator('.downloads-section a')).to_have_count(0)
        assert page.locator('#mainModal').evaluate('(m) => m.scrollWidth <= m.clientWidth + 1')
        page.locator('.episode-nav').get_by_text('Previous').click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 4')
        page.locator('#modalBackBtn').click()
        expect(page.locator('.choice')).to_have_count(30)
        with page.expect_request('**/api/download-options/royaldrama'):
            page.get_by_role('button', name='Download season').click()
        expect(page.locator('.season-progress')).to_contain_text('30 of 30 available')
        page.locator('#modalBackBtn').click()
        expect(page.locator('.choice')).to_have_count(30)
        expect(page.locator('.choice').first).to_have_text('Episode 1')
        page.keyboard.press('Escape')
        field.fill('Dune')
        page.locator('#sourceToggle').click()
        page.locator('#providerEgydead').click()
        expect(cards).to_have_count(2)
        expect(page.locator('#searchStatus a')).to_have_attribute('href', 'https://egydead.ca/search/Dune')
        cards.filter(has_text='1984').click()
        expect(page.get_by_role('link', name='View announcement')).to_have_attribute('href', 'https://t.me/egydead2/123')
        expect(page.get_by_role('button', name='Watch on Akwam')).to_have_count(0)
        page.keyboard.press('Escape')
        cards.filter(has_text='2024').click()
        expect(page.get_by_role('button', name='Watch on Akwam')).to_be_visible()
        # Sharing a catalogue listing must keep its publisher and its year.
        # Intercept the share sheet so this test never sends anything externally.
        page.evaluate("""Object.defineProperty(navigator, 'share', {
            value: async ({url}) => { window.sharedUrl = url; }
        })""")
        page.locator('#shareModalBtn').click()
        shared_url = page.evaluate('window.sharedUrl')
        assert shared_url.startswith('http://app.test/?item=')
        page.keyboard.press('Escape')
        page.goto(shared_url)
        expect(page.get_by_role('link', name='Open EgyDead')).to_be_visible()
        expect(page.get_by_role('button', name='Watch on Akwam')).to_be_visible()
        page.keyboard.press('Escape')
        field.fill('Saved search')
        page.locator('#sourceToggle').click()
        page.locator('#providerEgydead').click()
        expect(page.locator('#searchStatus')).to_contain_text('Saved catalogue from 20 Dec 2026')
        expect(page.locator('#searchStatus a')).to_have_attribute('href', 'https://egydead.ca/search/Saved%20search')
        cards.click()
        expect(page.locator('.embed-frame-stage iframe')).to_be_visible()
        page.keyboard.press('Escape')
        page.locator('#sourceToggle').click()
        page.locator('#providerAll').click()
        field.fill('Unavailable & more')
        page.locator('#sourceToggle').click()
        page.locator('#providerEgydead').click()
        open_site = page.locator('#noMatches').get_by_role('link', name='Open EgyDead')
        expect(open_site).to_have_attribute('href', 'https://egydead.ca/search/Unavailable%20%26%20more')
        page.get_by_role('button', name='Search all sources').click()
        expect(cards).to_have_count(6)
        field.fill(episode_link)
        field.press('Enter')
        expect(cards.locator('strong')).to_have_text('حلم أشرف')
        expect(cards.locator('.chapter-number')).to_have_text('S2 E35')
        expect(cards).to_have_accessible_name('Open حلم أشرف 2025 S2 E35 EgyDead')
        expect(cards).to_have_accessible_description('Season 2, episode 35')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        field.fill(long_link + '?tracking=private#anchor')
        field.press('Enter')
        expect(cards).to_have_count(1)
        expect(field).to_have_value(long_link)
        expect(page.locator('#sourceToggle')).to_contain_text('EgyDead')
        assert 'private' not in page.url and 'anchor' not in page.url
        page.reload()
        expect(page.locator('#resultsTitle')).to_have_text('EgyDead title')
        cards.click()
        page.get_by_role('button', name='Load more seasons').click()
        seasons = page.locator('#modalList .list-item')
        expect(seasons).to_have_count(3)
        expect(seasons.first).to_have_text('Season 1')
        seasons.first.click()
        episodes = page.locator('.episode-item')
        expect(episodes).to_have_count(36)
        page.locator('.episode-filter-input').fill('37')
        page.get_by_role('button', name='Load more episodes').click()
        page.get_by_role('button', name='Retry loading episodes').click()
        expect(episodes).to_have_count(38)
        expect(page.locator('.episode-filter-input')).to_have_value('37')
        expect(episodes.nth(36)).to_be_focused()
        episodes.nth(36).press('Enter')
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 37')
        page.locator('.episode-nav').get_by_text('Next').click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 38')
        page.locator('#modalBackBtn').click()
        expect(episodes).to_have_count(38)
        page.locator('#modalBackBtn').click()
        expect(seasons).to_have_count(3)
        seasons.first.click()
        with page.expect_request('**/api/egydead/episodes?offset=6'):
            page.get_by_role('button', name='Load more episodes').click()
        page.locator('#modalBackBtn').click()
        episode_requests[-1].fulfill(json={'episodes': []})
        expect(seasons).to_have_count(3)
        expect(episodes).to_have_count(0)
        seasons.first.click()
        expect(page.locator('#modalTitle')).to_have_text('Long series · Season 1')
        expect(episodes).to_have_count(36)
        episodes.last.click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 36')
        page.locator('.episode-nav').get_by_text('Next').click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 37')
        page.locator('.episode-nav').get_by_text('Next').click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 38')
        expect(page.locator('.episode-nav button').last).to_be_disabled()
        page.locator('#modalBackBtn').click()
        expect(episodes).to_have_count(38)
        page.keyboard.press('Escape')
        for provider in ('faselhd', 'wecima', 'egydead', 'sahid4u', 'akwam'):
            field.fill('Season test')
            page.locator('#sourceToggle').click()
            page.locator(f'.provider-opt[data-value="{provider}"]').click()
            expect(cards).to_have_count(1)
            cards.click()
            if provider != 'akwam':
                season = page.get_by_role('button', name='Season 1')
                season.press('Enter')
            expect(page.locator('.episode-item')).to_have_count(3)
            with page.expect_request('**/api/download-options/' + provider):
                page.get_by_role('button', name='Download season').click()
            expect(page.locator('.season-progress')).to_contain_text('3 of 3 available')
            expect(page.locator('.season-row select')).to_have_count(3)
            page.get_by_role('button', name='Go back', exact=True).click()
            expect(page.locator('.episode-item')).to_have_count(3)
            page.locator('.episode-item').first.click()
            if provider == 'akwam':
                page.get_by_text('480p', exact=True).click()
            expect(page.locator('.ep-nav-title')).to_have_text('Episode 1')
            expect(page.locator('.episode-nav button').first).to_be_disabled()
            for number in (2, 3):
                page.locator('.episode-nav').get_by_text('Next').click()
                expect(page.locator('.ep-nav-title')).to_have_text(f'Episode {number}')
            expect(page.locator('.episode-nav button').last).to_be_disabled()
            page.locator('.episode-nav').get_by_text('Previous').click()
            expect(page.locator('.ep-nav-title')).to_have_text('Episode 2')
            if provider == 'akwam':
                expect(page.locator('#modalTitle')).to_contain_text('Episode 2 · 480p')
                page.locator('#modalBackBtn').click()
                expect(page.locator('.quality-tag')).to_have_count(2)
            page.locator('#modalBackBtn').click()
            expect(page.locator('.episode-item')).to_have_count(3)
            if provider != 'akwam':
                page.locator('#modalBackBtn').click()
                expect(season).to_be_visible()
            expect(page.locator('#modalBackBtn')).to_be_hidden()
            page.keyboard.press('Escape')
        page.locator('#navigation [data-view=home]').click()
        verify_fasel_failover(page)
        page.clock.install()
        page.evaluate("Object.defineProperty(navigator, 'connection', {value: {effectiveType: '4g', saveData: false}})")
        page.locator('.steps [title="Dune: Part Two"]').click()
        watch = page.get_by_role('button', name='Watch now')
        with page.expect_request('**/api/akwam-stream?*'):
            watch.click()
        assert featured_requests == ['search'], 'A remake from a different year must be ignored'
        expect(page.locator('#modalTitle')).to_contain_text('480p')
        page.get_by_role('button', name='Change quality').click()
        page.locator('.quality-play').filter(has_text='720p').click()
        expect(page.locator('#modalTitle')).to_contain_text('720p')
        smaller = page.get_by_role('button', name='Switch to 480p')
        expect(smaller).to_be_hidden()
        page.clock.fast_forward(8500)
        with page.expect_request('**/api/akwam-stream?*'):
            smaller.click()
        expect(page.locator('#modalTitle')).to_contain_text('480p')
        expect(smaller).to_have_count(0)
        page.get_by_role('button', name='Change quality').click()
        expect(page.locator('.quality-tag')).to_have_count(2)
        expect(page.locator('#modalBackBtn')).to_be_hidden()
        page.keyboard.press('Escape')
        page.evaluate('navigator.connection.saveData = true')
        featured_requests.clear()
        with page.expect_request('**/api/akwam-stream?*'):
            watch.click()
        assert not featured_requests
        expect(page.locator('#modalTitle')).to_contain_text('480p')
        page.keyboard.press('Escape')
        page.evaluate('navigator.connection.saveData = false')
        for results in ([featured, dict(featured, url=featured['url'].replace('1303', '1304'))],
                        [dict(featured, type='series')], [dict(featured, catalogue_only=True)],
                        [dict(featured, name='Dune')]):
            featured_results = results
            featured_requests.clear()
            with page.expect_request('**/api/akwam-stream?*'):
                watch.click()
            assert featured_requests == ['search']
            page.keyboard.press('Escape')
        featured_results = [featured]
        for featured_mode in ('wrong-title', 'error'):
            featured_requests.clear()
            with page.expect_request('**/api/akwam-stream?*'):
                watch.click()
            assert featured_requests == ['search', 'watch'] + (['resolve'] if featured_mode == 'error' else [])
            expect(page.locator('#modalTitle')).to_have_text('Dune: Part Two · 480p')
            page.keyboard.press('Escape')
        featured_mode = 'stuck'
        with page.expect_request('**/api/stuck.mp4'):
            watch.click()
        expect(page.locator('#modalTitle')).to_have_text('Dune: Part Two · EgyDead')
        page.clock.fast_forward(8000)
        page.locator('video').dispatch_event('progress')
        with page.expect_request('**/api/akwam-stream?*'):
            page.clock.fast_forward(4100)
        expect(page.locator('#modalTitle')).to_have_text('Dune: Part Two · 480p')
        page.get_by_role('button', name='Change quality').click()
        expect(page.locator('#modalBackBtn')).to_be_hidden()
        page.keyboard.press('Escape')
        featured_mode = 'slow-search'
        with page.expect_request('**/api/egydead/search?*'):
            watch.click()
        with page.expect_request('**/api/akwam-stream?*'):
            page.clock.fast_forward(7600)
        page.keyboard.press('Escape')
        for featured_mode, path in [('slow-search', '**/api/egydead/search?*'), ('stuck', '**/api/stuck.mp4')]:
            count = len(waiting_for_video)
            with page.expect_request(path):
                watch.click()
            page.keyboard.press('Escape')
            page.clock.fast_forward(17000)
            expect(page.locator('#overlay')).to_be_hidden()
            assert len(waiting_for_video) == count
        featured_mode = 'broken-mp4'
        featured_results = []
        watch.click()
        page.get_by_role('button', name='Change quality').click()
        page.locator('.quality-play').filter(has_text='720p').click()
        expect(smaller).to_be_visible(timeout=3500)
        page.keyboard.press('Escape')
        featured_mode = 'no-qualities'
        featured_results = [featured]
        with page.expect_response('**/api/cors-proxy?*'):
            page.get_by_role('button', name='Open Dune: Part Two 2024').click()
        # A failed Akwam lookup must leave the matching stream usable. A
        # manual choice also keeps its own retry and never auto-switches.
        stream = page.get_by_role('button', name='Stream on EgyDead')
        expect(stream).to_be_enabled()
        expect(page.locator('#modalList .quality-tag')).to_have_count(1)
        stream.click()
        expect(page.get_by_role('button', name='Retry playback')).to_be_visible()
        page.clock.fast_forward(15000)
        expect(page.locator('#modalTitle')).to_have_text('Dune: Part Two · EgyDead')
        page.keyboard.press('Escape')
        expect(page.locator('#modalList')).to_be_empty()
        for route in waiting_for_video + held_requests:
            route.abort()
        verify_akwam_link(page)
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    run()

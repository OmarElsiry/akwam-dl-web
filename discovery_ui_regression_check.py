"""Exercise live discovery in Chromium, with an accelerated clock and no external traffic."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).parent
SITE = 'https://app.test/'
SOURCES = ('akwam', 'egydead', 'sahid4u', 'wecima', 'faselhd', 'royaldrama')
LISTINGS = (*SOURCES, 'akwam.arabic')
LOCAL = ('akwam', 'sahid4u', 'wecima')
MINUTE = 60_000


class Catalogue:
    def __init__(self, browser, *, different_years=False):
        self.page = browser.new_page()
        self.page.clock.install(time=datetime(2026, 6, 1, 0, 5, tzinfo=timezone.utc))
        self.page.set_default_timeout(4500)
        self.errors, self.details, self.pending = [], [], []
        self.calls = Counter()
        self.hold, self.down, self.partial = set(), set(), set()
        self.edition = 'First'
        self.different_years = different_years
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.route('**/*', self.respond)

    def close(self):
        assert not self.pending and not self.errors, (self.pending, self.errors)
        self.page.close()

    def listing(self, key):
        source = key.split('.')[0]
        def card(section, n):
            slug = f'{self.edition}-{source}-{section}-{n}'
            name = f'{self.edition} {source} {section} {n}'
            series = section == 'series'
            record = {'name': name, 'type': 'series' if series else 'movie', 'source': source,
                      'url': f'https://{source}.test/{slug}', 'poster': 'https://img.test/cover.jpg', 'year': '2026'}
            if source == 'faselhd':
                record.update(url=f'https://faselhd.online/{slug}/', slug=slug, post_id=1000 + n)
            if section == 'movies' and n == 0:
                record['name'] = 'Shared Title'
                if self.different_years and source == 'egydead':
                    record.update(name='Shared: Title', year='2025')
                elif source == 'egydead':
                    record.pop('year')
            if section == 'movies' and source == 'akwam' and n in [6, 7]:
                record['name'] = 'Shared Title مدبلج' if n == 6 else 'Shared Title'
                record['year'] = '2026' if n == 6 else '1983'
            if section == 'movies' and source == 'wecima' and n == 7:
                record['name'] = '<img onerror=alert(1)>'
            if section == 'movies' and source in ('wecima', 'faselhd') and n == 5:
                record['name'] = 'Same Release'
                record['poster'] = f'https://img.test/{source}.jpg'
            return record

        now = self.page.evaluate('Math.floor(Date.now()/1000)')
        rows = {}
        for section in ['movies', 'series', 'arabic']:
            if source == 'akwam' and (section == 'arabic') != (key == 'akwam.arabic'):
                continue
            if section == 'arabic' and source not in LOCAL or section == 'series' and source in self.partial:
                continue
            items = [card(section, n) for n in range(8)]
            rows[section] = {'updated': now, 'items': items + [items[0]]}
        return {'source': source, 'sections': rows, 'partial': source in self.partial}

    def respond(self, route):
        url = urlsplit(route.request.url)
        if url.hostname in ('img.test', 'images.metahub.space', 'img-akwam.dl365s.com'):
            return route.fulfill(path=ROOT / 'artwork/227-poster.jpg')
        if url.hostname != 'app.test':
            return route.abort()
        if not url.path.startswith('/api/'):
            return route.fulfill(path=ROOT / (url.path[1:] or 'index.html'))
        if url.path.startswith('/api/discover/'):
            source = url.path.split('/')[-1]
            assert source in SOURCES
            if source == 'akwam':
                assert url.query in ('group=main', 'group=arabic')
                if url.query == 'group=arabic':
                    source += '.arabic'
            self.calls[source] += 1
            if source in self.hold:
                return self.pending.append((source, route))
            if source in self.down:
                return route.fulfill(status=503, json={})
            return route.fulfill(json=self.listing(source))
        if url.path == '/api/faselhd/search':
            return route.fulfill(json={'results': [{'name': 'Search match', 'type': 'movie',
                                                     'url': 'https://faselhd.online/match/'}]})
        self.details.append(url)
        return route.fulfill(status=502, json={})

    def release(self):
        self.hold.clear()
        while self.pending:
            source, route = self.pending.pop()
            route.fulfill(json=self.listing(source))


def live_pages(browser):
    site = Catalogue(browser)
    page = site.page
    site.hold.update(('sahid4u', 'akwam.arabic'))
    page.goto(SITE, wait_until='domcontentloaded')
    slides = page.locator('.steps button')
    expect(slides).to_have_count(6)
    assert site.calls == Counter(LISTINGS)
    expect(page.locator('[data-section=series]')).to_contain_text('First akwam')
    expect(page.locator('[data-section=egypt]')).not_to_contain_text('First akwam')
    arrow = page.get_by_role('button', name='Next featured movie')
    arrow.click()
    initial = page.locator('.feature h1').inner_text()
    site.release()
    expect(slides).to_have_count(7)
    expect(page.locator('.feature h1')).to_have_text(initial)
    expect(arrow).to_be_focused()
    assert page.locator('.film-logo').count() == 0
    movies = page.locator('[data-section=movies] .pick')
    shows = page.locator('[data-section=series] .pick')
    local = page.locator('[data-section=egypt] .pick')
    for row in [movies, shows, local]:
        expect(row).to_have_count(18)
        providers = row.locator('.provider-badge').all_text_contents()
        limit = 6 if row == local else 3
        assert set(Counter(providers).values()) == {limit}
        assert len(set(providers[:18 // limit])) == 18 // limit
    names = slides.evaluate_all("els => els.map(el => el.getAttribute('aria-label').slice(5))")
    names += movies.locator('strong').all_text_contents() + local.locator('strong').all_text_contents()
    assert len(set(names)) == len(names), names

    for width in (320, 390, 670, 768, 1120, 1440):
        page.set_viewport_size({'width': width, 'height': 850})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
        expect(page.locator('.feature-cover')).to_be_visible()
        art = page.locator('.feature-cover').bounding_box()
        controls = page.locator('.feature-controls').bounding_box()
        assert art['y'] + art['height'] <= controls['y'] or art['x'] + art['width'] <= controls['x'], width
    page.get_by_role('button', name='Next featured movie').click()
    expect(page.locator('.feature h1')).not_to_have_text(initial)
    page.get_by_role('button', name='Previous featured movie').click()
    expect(page.locator('.feature h1')).to_have_text(initial)
    slides.first.click()
    page.locator('.hero-save').click()
    expect(page.locator('.hero-save')).to_have_attribute('aria-pressed', 'true')
    page.locator('[data-section=movies] a[data-view=movies]').click()
    # Duplicate listings collapse, while the dub and remake remain.
    expect(page.locator('.collection-count')).to_have_text('66 titles')
    names, dubs = [], []
    for size in (24, 24, 18):
        expect(page.locator('.pick')).to_have_count(size)
        names.extend(page.locator('.pick strong').all_text_contents())
        dubs.extend(page.locator('.pick .metadata').get_by_text('Dubbed').all_text_contents())
        expect(page.locator('.pick strong img')).to_have_count(0)
        if size == 24:
            page.locator('.page-next').click()
            expect(page.locator('.pick').first).to_be_focused()
    assert len(names) == 6 * 8 - 6 + 3 * 8 and names.count('Shared Title') == 3
    assert names.count('<img onerror=alert(1)>') == 1 and len(dubs) == 1
    expect(page.locator('.page-next')).to_be_disabled()
    same = page.evaluate("discovery.selection().movies.find(i => i.name === 'Same Release')")
    assert same['source'] == 'wecima' and same['url'].startswith('https://wecima.test/')
    assert same['poster'].endswith('/faselhd.jpg') and same['backdrop'].endswith('/wecima.jpg')
    page.locator('#navigation [data-view=series]').click()
    expect(page.locator('.collection-count')).to_have_text('48 titles')
    expect(page.locator('.pick')).to_have_count(24)
    page.go_back()
    expect(page.locator('.collection-count')).to_have_text('66 titles')
    expect(page.locator('.pick')).to_have_count(24)
    page.goto(SITE + '?view=egypt')
    expect(page.locator('.collections h1')).to_have_text('Arabic cinema')
    expect(page.locator('.pick')).to_have_count(24)
    page.locator('#navigation [data-view=home]').click()
    expect(page.locator('.hero-save')).to_have_attribute('aria-pressed', 'true')
    assert site.calls == Counter(LISTINGS)

    # Opening a live slide keeps the exact provider, slug and post ID.
    fasel = page.locator('.steps [aria-label*="faselhd"]')
    fasel.click()
    expect(page.locator('.feature .provider-badge')).to_have_text('FaselHD')
    page.locator('.feature .btn-primary').click()
    expect(page.locator('.unavailable')).to_be_visible()
    assert len(site.details) == 1
    assert site.details[0].path.startswith('/api/faselhd/post/10') and 'slug=First-faselhd-' in site.details[0].query
    page.keyboard.press('Escape')
    site.close()


def slow_artwork(browser, *, legacy=False):
    site = Catalogue(browser)
    page = site.page
    if legacy:
        page.add_init_script('delete window.IntersectionObserver')
    held, retries, own_art = [], [], []
    listing = site.listing

    def unique_posters(key):
        data = listing(key)
        for name, section in data['sections'].items():
            for n, item in enumerate(section['items']):
                item['poster'] = f'https://faselhd.online/public/upload/cover/{key}-{name}-{n}.webp'
        return data

    def resize(route):
        url = urlsplit(route.request.url)
        params = parse_qs(url.query)
        retries.append(params['url'][0])
        assert params['output'] == ['webp']
        assert 'referer' not in route.request.headers
        route.fulfill(path=ROOT / 'artwork/227-poster.jpg')

    site.listing = unique_posters
    page.on('request', lambda r: own_art.append(r.url) if r.url.startswith(
        (SITE + 'api/proxy-image', SITE + 'artwork/')) else None)
    page.route('https://faselhd.online/public/upload/cover/**', held.append)
    page.route('https://images.weserv.nl/**', resize)
    page.set_viewport_size({'width': 1280, 'height': 850})
    page.goto(SITE, wait_until='domcontentloaded')
    expect(page.locator('.steps button')).to_have_count(7)
    movies = page.locator('[data-section=movies] .poster')
    series = page.locator('[data-section=series] .poster')
    expect(movies.first).to_be_in_viewport()
    expect(series.first).not_to_be_in_viewport()
    page.wait_for_function("document.querySelectorAll('.pick').length === 54")
    page.clock.fast_forward(200)
    assert 0 < len(held) <= 8, 'Only the banner and visible movie posters should start'
    assert not retries and not own_art
    # Switch away from an in-flight publisher image before its retry fires.
    old = page.evaluate("discovery.selection().featured[0].poster")
    with page.expect_request(old):
        page.locator('.steps button').nth(1).click()
    page.get_by_role('button', name='Next featured movie').click()
    page.clock.fast_forward(1800)
    expect(page.locator('.feature-cover')).to_be_visible()
    expect(movies.first.locator('img').first).to_be_visible()
    assert retries and old not in retries
    assert not any('-series-' in url for url in retries)
    assert not own_art
    # Prefer the working rendition for a short time on this device.
    series.first.scroll_into_view_if_needed()
    expect(series.first.locator('img').first).to_be_visible()
    assert any('-series-' in url for url in retries)
    assert not any('-series-' in route.request.url for route in held)
    page.unroute('https://faselhd.online/public/upload/cover/**')
    for route in held:
        route.fulfill(path=ROOT / 'artwork/227-poster.jpg')
    assert page.locator('.backdrop img').first.get_attribute('src').startswith('https://images.weserv.nl/')
    page.route('https://faselhd.online/public/upload/cover/**',
               lambda r: r.fulfill(path=ROOT / 'artwork/227-poster.jpg'))
    # The preference must expire even if every subsequent resized image worked.
    page.clock.fast_forward(5 * MINUTE + 500)
    page.locator('#navigation [data-view=series]').click()
    first = page.locator('.pick img').first
    expect(first).to_be_visible()
    assert first.get_attribute('src').startswith('https://faselhd.online/')
    assert not own_art
    site.close()


def device_artwork(browser):
    site = Catalogue(browser)
    page = site.page
    images = []
    page.on('request', lambda r: images.append(r.url) if r.resource_type == 'image' else None)
    page.route('https://faselhd.online/**', lambda r: r.abort())
    page.route('https://images.weserv.nl/**', lambda r: r.abort())
    site.down.update(LISTINGS)
    page.goto(SITE)
    expect(page.locator('.film-logo')).to_be_visible()
    expect(page.locator('.pick').first.locator('img').first).to_be_visible()
    assert not any(url.startswith((SITE + 'api/proxy-image', SITE + 'artwork/')) for url in images)
    assert all(url.startswith('https://') and not url.startswith(SITE)
               for url in page.evaluate('allPicks.flatMap(i=>[i.poster,i.backdrop,i.logo].filter(Boolean))'))
    assert not any(url.startswith(SITE + 'static/') for url in images)
    page.route('**/static/*.jpg', lambda r: r.fulfill(path=ROOT / 'artwork/227-poster.jpg'))
    page.locator('#donateBtn').click()
    expect(page.locator('.donation-qr[src]')).to_have_count(2)
    page.locator('#closeDonation').click()
    page.goto(SITE + '?source=faselhd&q=match')
    images.clear()

    def show(url, fallback=None):
        page.evaluate("""([url, extra]) => {
            const item = {name:'Cover test',type:'movie',poster:url,thumbnail:extra};
            document.getElementById('resultsGrid').replaceChildren(poster(item));
        }""", [url, fallback])

    original = 'https://faselhd.online/public/upload/cover/example.webp'
    show(original, 'https://img.test/match.jpg')
    expect(page.locator('#resultsGrid img').first).to_be_visible()
    assert 'https://img.test/match.jpg' in images
    assert not any(url.startswith(SITE) for url in images), images
    images.clear()
    # Real published Arabic basenames are percent-encoded by the browser.
    encoded = original.replace('example', '%D9%81%D9%8A%D9%84%D9%85-madden-2026')
    show(encoded)
    expect(page.locator('#resultsGrid .missing-art')).to_have_text('Cover test')
    assert any(url.startswith('https://images.weserv.nl/') and parse_qs(urlsplit(url).query)['url'] == [encoded]
               for url in images)
    images.clear()
    # User-provided signed or unfamiliar addresses must never be given to a resizer.
    for url in [original + '?token=private', 'https://unknown.test/poster.webp', original.replace('example', 'a%2Fb'),
                original.replace('example', 'a%5Cb'), original.replace('example', 'a%252Fb'),
                SITE + 'api/proxy-image?url=https://img.test/photo.jpg', '/artwork/227-poster.jpg']:
        show(url)
        expect(page.locator('#resultsGrid .missing-art')).to_have_text('Cover test')
    assert not any(url.startswith((SITE, 'https://images.weserv.nl/')) for url in images), images
    site.close()


def artwork_recovery(browser):
    site = Catalogue(browser)
    page = site.page
    held, retries = [], []

    def unavailable(route):
        retries.append(route.request.url)
        route.abort()

    page.add_init_script("""Object.defineProperty(window, 'sessionStorage',
        {get() {throw new DOMException('Storage unavailable', 'SecurityError')}})""")
    page.route('https://mywecima1.boats/**', held.append)
    page.route('https://images.weserv.nl/**', unavailable)
    page.goto(SITE + '?source=faselhd&q=match')
    expect(page.locator('.result-item')).to_have_count(1)
    original = 'https://mywecima1.homes/uploads/thumbs/still.jpg'
    migrated = original.replace('mywecima1.homes', 'mywecima1.boats')
    with page.expect_request(migrated):
        page.evaluate("""url => document.querySelector('#resultsGrid').replaceChildren(
            poster({name:'Wide still',type:'movie',poster:url}))""", original)
    frame = page.locator('#resultsGrid .poster')
    expect(frame).to_be_in_viewport()
    with page.expect_event('requestfailed', predicate=lambda req: req.url.startswith('https://images.weserv.nl/')):
        page.clock.fast_forward(1500)
    assert len(held) == len(retries) == 1
    # A slow original must still win if the alternative fails first.
    held.pop().fulfill(path=ROOT / 'artwork/tt1877830-background.jpg')
    expect(frame.locator('img')).to_be_visible()
    expect(frame.locator('img')).to_have_attribute('src', migrated)
    expect(frame.locator('img')).to_have_css('object-fit', 'contain')
    expect(frame.locator('canvas')).to_have_count(1)
    assert not held and not site.details
    site.close()


def daily_rotation(browser):
    for single in (False, True):
        site = Catalogue(browser, different_years=True)
        if single:
            site.down.update(set(LISTINGS) - {'faselhd'})
        page = site.page
        # Start 55 minutes before midnight in Cairo, on a device in another time zone.
        page.clock.set_system_time(datetime(2026, 6, 1, 20, 5, tzinfo=timezone.utc))
        page.goto(SITE)
        steps = page.locator('.steps button')
        expect(steps).to_have_count(2 if single else 7)
        def lineup():
            return steps.evaluate_all('buttons => buttons.map(b => b.title)')
        first = lineup()
        assert len(first) == len(set(first))
        page.clock.fast_forward(54 * MINUTE)
        page.wait_for_function("() => !document.querySelector('[aria-busy=true]')")
        assert first == lineup()
        # Cross Cairo midnight without needing to reload the document.
        page.clock.fast_forward(2 * MINUTE)
        expect(steps.first).not_to_have_attribute('title', first[0])
        after = lineup()
        assert first[1:] != after[1:] and len(set(after)) == len(after)
        page.reload()
        expect(steps).to_have_count(len(after))
        assert after == lineup()
        page.locator('#navigation [data-view=today]').click()
        date = page.locator('.day-label')
        expect(date).to_contain_text('2 June')
        page.clock.fast_forward(24 * 60 * MINUTE)
        expect(date).to_contain_text('3 June')
        expect(page.locator('.pick').first).to_be_visible()
        site.close()


def refresh_and_recover(browser):
    site = Catalogue(browser)
    page = site.page
    page.goto(SITE)
    expect(page.locator('.steps button')).to_have_count(7)
    # An hourly revalidation must not displace today's headline.
    before = page.locator('.steps button').first.get_attribute('title')
    page.clock.fast_forward(56 * MINUTE)
    page.wait_for_function("JSON.parse(localStorage.getItem('vortexDiscovery.v2.akwam')).sections.movies.updated * 1000 > Date.now() - 60000")
    expect(page.locator('.steps button').first).to_have_attribute('title', before)
    assert site.calls == Counter({s: 2 for s in LISTINGS})
    site.down.add('akwam')
    site.partial.add('wecima')
    site.edition = 'Second'
    page.clock.fast_forward(16 * MINUTE)
    movies = page.locator('[data-section=movies]')
    shows = page.locator('[data-section=series]')
    expect(movies).to_contain_text('Second faselhd')
    expect(movies).to_contain_text('First akwam')
    expect(movies).to_contain_text('Second wecima')
    expect(shows).to_contain_text('First wecima')
    assert site.calls == Counter({s: 3 for s in LISTINGS})
    site.down.clear()
    site.partial.clear()
    page.clock.fast_forward(2 * MINUTE + 1000)
    expect(movies).to_contain_text('Second akwam')
    expect(shows).to_contain_text('Second wecima')
    assert site.calls == Counter({s: 3 + (s in ('akwam', 'wecima')) for s in LISTINGS})
    page.reload()
    expect(movies).to_contain_text('Second akwam')
    assert sum(site.calls.values()) == 3 * len(LISTINGS) + 2
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {configurable:true, value:true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    site.edition = 'Third'
    page.clock.fast_forward(20 * MINUTE)
    assert sum(site.calls.values()) == 3 * len(LISTINGS) + 2
    page.evaluate("""() => {
        delete document.hidden;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(movies).to_contain_text('Third akwam')
    assert sum(site.calls.values()) == 4 * len(LISTINGS) + 2

    # Never tear a title out from under a viewer's keyboard or a dialog.
    button = page.locator('[data-section=movies] .fav-toggle').first
    button.focus()
    site.edition = 'Fourth'
    page.clock.fast_forward(16 * MINUTE)
    page.wait_for_function("localStorage.getItem('vortexDiscovery.v2.akwam').includes('Fourth')")
    expect(button).to_be_focused()
    expect(movies).to_contain_text('Third akwam')
    page.locator('#searchInput').focus()
    expect(movies).to_contain_text('Fourth akwam')
    site.down.update(LISTINGS)
    page.clock.fast_forward(24 * 60 * MINUTE + 1000)
    expect(page.locator('.listing-note')).to_contain_text('offline picks')
    expect(page.locator('.film-logo')).to_be_visible()
    site.down.clear()
    page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(page.locator('.steps button')).to_have_count(7)
    site.close()


def camera_quality(browser):
    site = Catalogue(browser)
    page = site.page
    # Old snapshots lack the original badges and cannot be trusted on upgrade.
    page.add_init_script("""{
        const saved = {name:'Saved CAM', type:'movie', source:'akwam', url:'https://akwam.ss/movie/9/test',
            poster:'https://img.test/cover.jpg'};
        localStorage.setItem('vortexFavorites', JSON.stringify([saved]));
        const old = {...saved, name:'Stale unlabelled film'};
        localStorage.setItem('vortexDiscovery.v1.akwam', JSON.stringify({source:'akwam',
            sections:{movies:{updated:Date.now()/1000, items:[old]}}}));
    }""")
    original = site.listing

    def listing(key):
        data = original(key)
        for section in data['sections'].values():
            rows = section['items']
            rows[:0] = [dict(rows[1], name='Blocked ' + str(i), **fields) for i, fields in enumerate([
                {'quality':'CAM'}, {'badges':['HD-TC']}, {'url':'https://akwam.ss/movie/7/Film-HD%20TS'},
                {'label':'HD.CAMRip'}, {'quality_label':'نسخةHdTs'}, {'video_quality':'HDTC'}])]
            rows.insert(0, dict(rows[1], name='Blocked [CAM]'))
        return data

    site.listing = listing
    page.goto(SITE)
    expect(page.locator('.steps button')).to_have_count(7)
    assert site.calls == Counter(LISTINGS)
    assert page.evaluate("""() => Object.keys(localStorage).filter(k => k.startsWith('vortexDiscovery.v2.'))
        .every(k => !localStorage.getItem(k).includes('Blocked'))""")
    for visit in range(2):
        if visit:
            page.evaluate("""() => {
                const key = 'vortexDiscovery.v2.akwam';
                const cached = JSON.parse(localStorage.getItem(key));
                cached.sections.movies.items.unshift({...cached.sections.movies.items[0],
                    name:'Blocked cached movie', quality:'HDTC'});
                localStorage.setItem(key, JSON.stringify(cached));
            }""")
            page.reload()
            expect(page.locator('.steps button')).to_have_count(7)
        assert page.evaluate("""() => {
            const lists = Object.values(discovery.selection()).filter(Array.isArray);
            return lists.length === 7 && lists.every(list => list.length &&
                !list.some(card => /Blocked|Stale/.test(card.name)));
        }""")
    assert site.calls == Counter(LISTINGS)
    page.locator('#favoritesBtn').click()
    expect(page.locator('#favoritesList')).to_contain_text('Saved CAM')
    site.close()


def search_isolation(browser):
    site = Catalogue(browser)
    page = site.page
    page.goto(SITE + '?source=faselhd&q=match')
    expect(page.locator('.result-item')).to_have_count(1)
    assert not site.calls
    site.hold.update(LISTINGS)
    page.locator('#navigation [data-view=home]').click()
    expect(page.locator('#discover')).to_have_attribute('aria-busy', 'true')
    page.clock.fast_forward(2600)
    expect(page.locator('.listing-note')).to_contain_text('offline picks')
    assert len(site.pending) == len(LISTINGS)
    page.locator('#searchInput').fill('another')
    page.locator('#searchInput').press('Enter')
    expect(page.locator('.result-item')).to_have_count(1)
    site.release()
    page.wait_for_function("localStorage.getItem('vortexDiscovery.v2.akwam') !== null")
    page.clock.fast_forward(20 * MINUTE)
    expect(page.locator('#discover')).to_be_hidden()
    expect(page.locator('.result-item')).to_contain_text('Search match')
    assert site.calls == Counter(LISTINGS)
    site.close()


def shared_title(browser):
    site = Catalogue(browser)
    page = site.page
    page.goto(SITE + '?source=faselhd&q=match')
    token = page.evaluate("""encodeShareData({n:'Example', t:'movie', s:'faselhd', id:234,
                              slug:'example-234', u:'https://faselhd.online/example-234/'})""")
    page.goto(SITE + '?item=' + token)
    expect(page.locator('.unavailable')).to_be_visible()
    assert not site.calls and [r.path for r in site.details] == ['/api/faselhd/post/234']
    page.keyboard.press('Escape')
    expect(page.locator('.steps button')).to_have_count(7)
    assert site.calls == Counter(LISTINGS)
    site.close()


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        live_pages(browser)
        slow_artwork(browser)
        slow_artwork(browser, legacy=True)
        device_artwork(browser)
        artwork_recovery(browser)
        daily_rotation(browser)
        refresh_and_recover(browser)
        camera_quality(browser)
        search_isolation(browser)
        shared_title(browser)
        browser.close()
    print('Discovery UI passed: mixed catalogues, navigation, cache, rotation, refresh, outage and recovery.')


if __name__ == '__main__':
    run()

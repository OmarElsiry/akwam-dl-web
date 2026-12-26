"""Exercise live discovery in Chromium, with an accelerated clock and no external traffic."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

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
        if url.hostname == 'img.test':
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
    expect(slides).to_have_count(5)
    assert site.calls == Counter(LISTINGS)
    expect(page.locator('[data-section=series]')).to_contain_text('First akwam')
    expect(page.locator('[data-section=egypt]')).not_to_contain_text('First akwam')
    arrow = page.get_by_role('button', name='Next featured movie')
    arrow.click()
    initial = page.locator('.feature h1').inner_text()
    site.release()
    expect(slides).to_have_count(6)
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
    page.locator('[data-section=movies] a').click()
    # Duplicate listings collapse, while the dub and remake remain.
    expect(page.locator('.pick')).to_have_count(6 * 8 - 6 + 3 * 8)
    expect(page.locator('.pick strong').get_by_text('Shared Title', exact=True)).to_have_count(3)
    expect(page.locator('.pick .metadata').get_by_text('Dubbed')).to_have_count(1)
    expect(page.locator('.pick strong img')).to_have_count(0)
    expect(page.locator('.pick strong').get_by_text('<img onerror=alert(1)>')).to_have_count(1)
    same = page.evaluate("discovery.selection().movies.find(i => i.name === 'Same Release')")
    assert same['source'] == 'wecima' and same['url'].startswith('https://wecima.test/')
    assert same['poster'].endswith('/faselhd.jpg') and same['backdrop'].endswith('/wecima.jpg')
    page.locator('#navigation [data-view=series]').click()
    expect(page.locator('.pick')).to_have_count(48)
    page.go_back()
    expect(page.locator('.pick')).to_have_count(66)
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


def slow_artwork(browser):
    site = Catalogue(browser)
    page = site.page
    held, retries = [], []

    def proxy(route):
        retries.append(route.request.url)
        route.fulfill(path=ROOT / 'artwork/227-poster.jpg')

    page.route('https://img.test/**', held.append)
    page.route('**/api/proxy-image?*', proxy)
    page.set_viewport_size({'width': 1280, 'height': 850})
    page.goto(SITE, wait_until='domcontentloaded')
    expect(page.locator('.steps button')).to_have_count(6)
    movies = page.locator('[data-section=movies] .pick img')
    series = page.locator('[data-section=series] .pick img')
    banner = page.locator('.backdrop img').first
    expect(movies.first).to_be_in_viewport()
    expect(series.first).not_to_be_in_viewport()
    page.clock.fast_forward(3500)
    assert held and not retries
    page.get_by_role('button', name='Next featured movie').click()
    expect(banner).to_be_in_viewport()
    page.clock.fast_forward(3500)
    page.wait_for_function("document.querySelector('[data-section=movies] .pick img').naturalWidth > 0")
    assert retries and movies.first.get_attribute('src').startswith('/api/proxy-image?')
    # Switching slides cancels the old deadline. Hidden and off-screen
    # posters should continue to use their original, lazily loaded URL.
    for img in [banner, movies.last, series.first]:
        assert img.get_attribute('src').startswith('https://img.test/')
    page.clock.fast_forward(3500)
    expect(page.locator('.feature-cover')).to_be_visible()
    assert banner.get_attribute('src').startswith('/api/proxy-image?')
    series.first.scroll_into_view_if_needed()
    expect(series.first).to_be_in_viewport()
    page.evaluate("window.scrollTo({top:0, behavior:'instant'})")
    expect(series.first).not_to_be_in_viewport()
    page.clock.fast_forward(2000)
    assert series.first.get_attribute('src').startswith('https://img.test/')
    series.first.scroll_into_view_if_needed()
    expect(series.first).to_be_in_viewport()
    # Recover other images from the same host without another six-second stall.
    page.clock.fast_forward(2000)
    page.wait_for_function("document.querySelector('[data-section=series] .pick img').naturalWidth > 0", timeout=1800)
    assert series.first.get_attribute('src').startswith('/api/proxy-image?')
    assert movies.last.get_attribute('src').startswith('https://img.test/')
    page.unroute('https://img.test/**')
    for route in held:
        route.fulfill(path=ROOT / 'artwork/227-poster.jpg')
    assert banner.get_attribute('src').startswith('/api/proxy-image?')
    site.close()


def daily_rotation(browser):
    # A change in punctuation or conflicting provider years should not
    # schedule two identical headlines.
    site = Catalogue(browser, different_years=True)
    page = site.page
    page.goto(SITE)
    expect(page.locator('.steps button')).to_have_count(6)
    providers = Counter()
    titles = set()
    for hour in range(24):
        if hour:
            previous = page.locator('.feature h1').text_content()
            page.clock.fast_forward(60 * MINUTE)
            expect(page.locator('.feature h1')).not_to_have_text(previous)
        providers[page.locator('.feature .provider-badge').text_content()] += 1
        titles.add(page.evaluate("movieKey(document.querySelector('.feature h1').textContent)"))
    assert len(titles) == 24 and sorted(providers.values()) == [4] * 6
    site.close()


def refresh_and_recover(browser):
    site = Catalogue(browser)
    page = site.page
    page.goto(SITE)
    expect(page.locator('.steps button')).to_have_count(6)
    # The same programme must rotate at the next hour even when publishers
    # haven't added a single new title in the meantime.
    before = page.locator('.feature .provider-badge').text_content()
    page.clock.fast_forward(56 * MINUTE)
    expect(page.locator('.feature .provider-badge')).not_to_have_text(before)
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
    page.wait_for_function("localStorage.getItem('vortexDiscovery.v1.akwam').includes('Fourth')")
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
    expect(page.locator('.steps button')).to_have_count(6)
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
    page.wait_for_function("localStorage.getItem('vortexDiscovery.v1.akwam') !== null")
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
    expect(page.locator('.steps button')).to_have_count(6)
    assert site.calls == Counter(LISTINGS)
    site.close()


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        live_pages(browser)
        slow_artwork(browser)
        daily_rotation(browser)
        refresh_and_recover(browser)
        search_isolation(browser)
        shared_title(browser)
        browser.close()
    print('Discovery UI passed: mixed catalogues, navigation, cache, rotation, refresh, outage and recovery.')


if __name__ == '__main__':
    run()

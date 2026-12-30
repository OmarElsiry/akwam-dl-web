"""Daily browsing, Arabic controls and library migration on the Pages build.

All catalogues and user data are fixtures. Set LAZYUS_TEST_SITE to verify a
deployed build instead of the generated local static files.
"""
import base64
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
OLD = 'https://previous.test/'
SITE = os.getenv('LAZYUS_TEST_SITE', 'https://lazyus.pages.dev').rstrip('/') + '/'
LIST = [
    {'source': 'akwam', 'type': 'movie', 'name': 'فيلم تجريبي 2025', 'url': 'https://akwam.ss/movie/9090/example'},
    {'source': 'akwam', 'type': 'series', 'name': 'Example 2024', 'url': 'https://akwam.ss/series/9091/series'},
]
SEARCH = '''
<div class="entry-box"><a href="/movie/9090/example"><img src="https://img-akwam.dl365s.com/thumb/320x480/uploads/fixture.jpg">
    <span class="entry-title">Fixture Movie 2025</span></a></div>
<div class="entry-box"><a href="/series/9091/series"><img src="https://img-akwam.dl365s.com/thumb/320x480/uploads/fixture.jpg">
    <span class="entry-title">Fixture Series 2024</span></a></div>
'''


def legacy_page():
    result = subprocess.check_output(['node', '--input-type=module', '-e', """
        import legacy from './src/legacy.mjs';
        const response = await legacy.fetch(new Request('https://previous.test/?transfer=1'));
        console.log(JSON.stringify({body:await response.text(), headers:Object.fromEntries(response.headers)}));
    """], cwd=ROOT)
    old = json.loads(result)
    # The actual transfer page has one fixed production destination. Keep
    # synthetic transfers on the deployment under test, including previews.
    if SITE != 'https://lazyus.pages.dev/':
        old['body'] = old['body'].replace('https://lazyus.pages.dev/', SITE)
    return old


def check_cached_search(ctx):
    page = ctx.new_page()
    pending = []
    page.route('**/catalogue/**/search?**', pending.append)
    try:
        page.goto(SITE + '?q=Ghost+Soldier', wait_until='domcontentloaded')
        card = page.locator('#resultsGrid .result-item').filter(has_text='Ghost Soldier')
        expect(card).to_have_count(1)
        expect(page.locator('#skeletonGrid')).to_be_hidden()
        expect(page.locator('#searchStatus')).to_contain_text('1 ')
        card.click()
        # Choose a provider even if all of the live searches are still pending.
        for name in ['Wecima', 'Akwam', 'Shahid4u']:
            expect(page.locator('.choice .list-item').filter(has_text=name)).to_be_visible()
        page.locator('#closeModal').click()
        assert pending
        for request in pending:
            request.fulfill(status=503)
        pending.clear()
        expect(card).to_have_count(1)
        expect(card).to_be_focused()
        assert page.evaluate("""() => PublicDirectory.exactMovies('Ghost Soldier 2026', ['wecima'])
            .every(x => x.source === 'wecima') && !PublicDirectory.exactMovies('Ghost Soldier 2024', ['akwam']).length""")
        # The live feed uses encoded slugs but the bundled catalogue can
        # contain the same URL written in Arabic. Offer that source once.
        assert page.evaluate("""() => {
            const item = {source:'akwam', type:'movie', name:'عنوان تجريبي', year:'2025',
                url:'https://akwam.ss/movie/123/عنوان-تجريبي'};
            const encoded = new URL(item.url).href;
            discovery.recentMovies = () => [item, {...item, url:encoded}];
            const rows = PublicDirectory.exactMovies(item.name, ['akwam']);
            return rows.length === 1 && rows[0].url === encoded;
        }""")
    finally:
        page.close()
    print('Known releases remain selectable before live searches finish.')


def check_pagination(ctx):
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'hardwareConcurrency', {value:2})")
    page.goto(SITE + '?view=library', wait_until='domcontentloaded')
    page.evaluate("""() => {
        const rows = Array.from({length:24}, (_, i) => ({type:'movie', source:'akwam',
            name:'Film ' + String(i).padStart(2, '0'), year:String(1990 + i),
            url:'https://akwam.ss/movie/' + (1000+i) + '/example'}));
        for (const host of ['mywecima1.homes','mywecima1.lol','mywecima1.lat','mywecima1.boats']) {
            rows.unshift({source:'wecima', type:'movie', name:'Old bookmark 2025',
                url:'https://' + host + '/watch.php?vid=old-1'});
        }
        localStorage.setItem(state.storageKey, JSON.stringify(rows));
        readFavorites();
        updateFavBadge();
        renderDiscovery();
    }""")
    expect(page.locator('#favCountBadge')).to_have_text('25')
    assert page.evaluate('state.favorites[0].url') == 'https://mywecima1.boats/watch.php?vid=old-1'
    cards = page.locator('#discover .pick')
    expect(cards).to_have_count(12)
    for number in (2, 3):
        page.locator('#discover .page-next').click()
        expect(cards.first).to_be_focused()
        expect(page.locator('#discover .pagination [aria-current=page]')).to_have_text(str(number))
    expect(cards).to_have_count(1)
    expect(page.locator('#discover .page-next')).to_be_disabled()
    page.locator('#discover .fav-toggle').click()
    expect(page.locator('#discover .pagination [aria-current=page]')).to_have_text('2')
    expect(cards).to_have_count(12)
    page.locator('select[name=kind]').select_option('movie')
    expect(page.locator('#discover .pagination [aria-current=page]')).to_have_text('1')
    assert page.evaluate("""() => {
        document.getElementById('favoritesBtn').click();
        return document.activeElement.id === 'closeDrawer';
    }""")
    drawer = page.locator('#favoritesList .drawer-item')
    expect(drawer).to_have_count(12)
    drawer.last.focus()
    page.keyboard.press('ArrowDown')
    assert page.evaluate("document.activeElement.matches('#favoritesList .pagination button')")
    page.locator('#favoritesList .page-next').click()
    expect(drawer.first).to_be_focused()
    page.locator('#libraryFilter').fill('Film 02')
    expect(drawer).to_have_count(1)
    expect(drawer).to_contain_text('Film 02')
    expect(page.locator('#favoritesList nav')).to_be_hidden()
    page.keyboard.press('Escape')
    page.evaluate("""() => {
        setView('search');
        state.query = 'Film';
        state.results = [...state.favorites, {type:'series', source:'akwam',
            name:'Film series', year:'2025', url:'https://akwam.ss/series/911/example'}];
        renderResults(state.results);
    }""")
    results = page.locator('#resultsGrid .result-item')
    current = page.locator('#resultsPages [aria-current=page]')
    expect(results).to_have_count(12)
    page.locator('#resultsPages .page-next').click()
    expect(results.first).to_be_focused()
    expect(current).to_have_text('2')
    page.locator('#languageBtn').click()
    expect(current).to_have_text('2')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('#filterSort').select_option('year')
    expect(current).to_have_text('1')
    expect(results.first).to_contain_text('Film series')
    page.locator('#filterType').select_option('movie')
    expect(results.first).to_contain_text('Film 23')
    # A different source arrives late while the viewer uses a remote.
    page.locator('#resultsPages .page-next').focus()
    page.evaluate("""() => {
        const row = {type:'movie', name:'Film old', year:'1982', source:'akwam', url:'https://akwam.ss/movie/87/old'};
        state.results.push(row);
        renderResults([row]);
    }""")
    expect(page.locator('#resultsPages .page-next')).to_be_focused()
    page.locator('#resultsGrid .fav-toggle').first.focus()
    page.evaluate("""() => {
        const row = {...state.favorites[23], source:'sahid4u', url:'https://shahid4u.fans/فيلم-23/'};
        state.results.push(row);
        renderResults([row]);
    }""")
    expect(results.first).to_be_focused()
    expect(results.first.locator('.provider-badge')).to_contain_text('+1')
    results.last.focus()
    page.evaluate("""() => {
        const row = {type:'movie', name:'Film new', year:'2026', source:'akwam', url:'https://akwam.ss/movie/98/new'};
        state.results.push(row);
        renderResults([row]);
    }""")
    expect(current).to_have_text('2')
    expect(results.first).to_be_focused()
    expect(results.first).to_contain_text('Film 12')
    page.locator('#filterType').select_option('series')
    expect(results).to_have_count(1)
    expect(page.locator('#resultsPages')).to_be_hidden()
    page.close()
    print('Mobile pagination, URL migration, filtering, focus and late arrivals passed.')


def check(browser):
    errors, searches, documents = [], [], []
    old = legacy_page()
    content_policy = next(line.split(': ', 1)[1] for line in (DIST / '_headers').read_text().splitlines()
                          if 'Content-Security-Policy:' in line)
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, locale='ar-EG',
                              timezone_id='America/Los_Angeles', service_workers='block')
    ctx.set_default_timeout(12000)
    ctx.on('page', lambda p: p.on('pageerror', lambda error: errors.append(str(error))))

    def serve(route):
        target = urlsplit(route.request.url)
        if route.request.resource_type == 'document':
            documents.append(route.request.url)
        if target.hostname == 'previous.test':
            return route.fulfill(**old)
        if target.hostname != urlsplit(SITE).hostname:
            return route.abort()
        path = unquote(target.path)
        if path.startswith('/catalogue/'):
            if path == '/catalogue/akwam/search':
                searches.append(path)
                return route.fulfill(json={'page': {'html': SEARCH}})
            if path == '/catalogue/akwam/title':
                return route.fulfill(json={'page': {'html': '''
                    <a href="/watch/12/9090/example">720p</a>
                    <a href="/download/12/9090/example">720p</a>
                '''}})
            return route.fulfill(status=503, body='')
        if os.getenv('LAZYUS_TEST_SITE'):
            return route.continue_()
        file = DIST / (path[1:] or 'index.html')
        if file.is_file() and DIST in file.resolve().parents:
            return route.fulfill(path=file, headers={'Content-Security-Policy': content_policy})
        return route.fulfill(status=404)

    ctx.route('**/*', serve)
    page = ctx.new_page()
    # Ten minutes before midnight in Cairo, still early afternoon in Los Angeles.
    page.clock.install(time=datetime(2026, 12, 30, 21, 50, tzinfo=timezone.utc))
    page.goto(SITE, wait_until='domcontentloaded')
    expect(page.locator('html')).to_have_attribute('dir', 'rtl')
    expect(page.locator('.feature .film-logo')).to_be_visible()
    expect(page.locator('.steps button')).to_have_count(7)
    assert page.locator('.feature .film-logo').get_attribute('src').startswith('/artwork/')
    assert page.evaluate('discovery.selection().movies.every(x => !x.year || +x.year <= new Date().getFullYear())')
    for width in (320, 390, 768, 1024, 1440):
        page.set_viewport_size({'width': width, 'height': 844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
        assert page.evaluate("""() => [...document.querySelectorAll('.feature-actions button, .steps button')]
            .every(b => { const r=b.getBoundingClientRect(); return r.left>=0 && r.right<=innerWidth && r.width>=24 })""")
        if width < 960:
            page.locator('#navigation [data-view=home]').focus()
            page.keyboard.press('ArrowUp')
            assert page.evaluate("document.getElementById('discover').contains(document.activeElement)")
            page.evaluate('scrollTo(0,0)')
    page.locator('#favoritesBtn').focus()
    page.keyboard.press('ArrowLeft')
    expect(page.locator('#languageBtn')).to_be_focused()
    page.locator('[data-section=movies] .rail-controls .arrow').last.click()
    expect(page.locator('[data-section=movies] .rail-controls .arrow').first).to_be_enabled()
    assert page.locator('.rail').first.evaluate('el => el.scrollLeft') < 0
    page.locator('[data-section=movies] .rail-controls .arrow').first.click()
    expect(page.locator('[data-section=movies] .rail-controls .arrow').first).to_be_disabled()
    page.locator('.details-btn').click()
    page.locator('.detail-actions .btn-secondary:not(.fav-toggle)').click()
    expect(page.locator('.publisher-downloads[open]')).to_be_visible()
    expect(page.locator('.publisher-downloads summary')).to_contain_text('تحميل')
    page.locator('#modalBackBtn').click()
    expect(page.locator('.film-details')).to_be_visible()
    # A new day must not replace the dialog's return target while it is in use.
    current = page.locator('.steps button[aria-pressed=true]')
    previous_title = current.get_attribute('title')
    page.clock.fast_forward(11 * 60_000)
    expect(page.locator('.film-details')).to_be_visible()
    expect(current).to_have_attribute('title', previous_title)
    page.keyboard.press('Escape')
    expect(page.locator('.details-btn')).to_be_focused()
    page.locator('#searchInput').focus()
    expect(current).not_to_have_attribute('title', previous_title)
    page.locator('#navigation [data-view=today]').click()
    date = page.locator('.day-label')
    expect(date).to_be_visible()
    previous_date = date.inner_text()
    first_pick = page.locator('.pick .title-info strong').first
    previous_pick = first_pick.inner_text()
    page.clock.fast_forward(24 * 60 * 60_000)
    expect(date).not_to_have_text(previous_date)
    expect(first_pick).not_to_have_text(previous_pick)
    page.locator('select[name=kind]').select_option('series')
    assert page.locator('.pick:visible').count() > 0
    page.locator('#languageBtn').click()
    expect(page.locator('select[name=kind]')).to_have_value('series')
    expect(page.locator('html')).to_have_attribute('lang', 'en')
    page.locator('#favoritesBtn').click()
    page.go_back()
    expect(page.locator('#drawer')).not_to_have_class('drawer active')
    expect(page.locator('#favoritesBtn')).to_have_attribute('aria-expanded', 'false')
    page.set_viewport_size({'width': 390, 'height': 844})
    # Tapping the collapsed filter must not move the target before click.
    page.locator('#sourceToggle').click()
    page.locator('#providerAkwam').click()
    page.locator('#searchInput').fill('Fixture')
    page.locator('#searchBtn').click()
    expect(page.locator('#resultsGrid .result-item')).to_have_count(2)
    page.locator('#filterType').select_option('series')
    page.locator('#filterSort').select_option('year')
    count = len(searches)
    for lang in ('ar', 'en'):
        page.locator('#languageBtn').click()
        expect(page.locator('html')).to_have_attribute('lang', lang)
        expect(page.locator('#filterType')).to_have_value('series')
        expect(page.locator('#filterSort')).to_have_value('year')
        expect(page.locator('#resultsGrid .result-item:visible')).to_have_count(1)
        assert len(searches) == count

    # Import is opt-in and the list travels exclusively in the fragment.
    page.goto(OLD + '?transfer=1')
    page.evaluate("list => localStorage.setItem('lazyusFavorites', JSON.stringify(list))", LIST)
    page.reload()
    expect(page.locator('button')).to_be_visible()
    page.locator('button').click()
    expect(page.locator('#btnImportConfirm')).to_be_visible()
    assert not any('import=' in request or 'favs=' in request for request in documents)
    assert page.evaluate("localStorage.getItem('lazyusFavorites')") is None
    page.locator('#btnImportConfirm').click()
    expect(page.locator('#discover .pick')).to_have_count(2)
    expect(page.locator('#discover')).to_contain_text('تجريبي')
    page.locator('select[name=kind]').select_option('movie')
    page.locator('#discover .fav-toggle:visible').focus()
    page.keyboard.press('Enter')
    expect(page.locator('.empty-state button')).to_be_focused()
    page.locator('.empty-state button').click()
    expect(page.locator('.pick:visible')).to_have_count(1)
    # An import pasted into a tab already on / is a hash-only navigation.
    page.goto(SITE)
    shared = [{'s': f['source'], 't': f['type'], 'n': f['name'], 'u': f['url']} for f in LIST]
    token = base64.urlsafe_b64encode(json.dumps(shared).encode()).decode().rstrip('=')
    page.evaluate("code => location.hash='import='+code", token)
    page.locator('#btnImportConfirm').click()
    expect(page.locator('.pick')).to_have_count(2)
    other = ctx.new_page()
    other.goto(SITE + '?view=library')
    expect(other.locator('.pick')).to_have_count(2)
    page.goto(SITE)
    page.locator('.feature .hero-save').click()
    expect(other.locator('.pick')).to_have_count(3)
    other.locator('.pick-shell').filter(has_text='تجريبي').locator('.fav-toggle').click()
    expect(page.locator('#favCountBadge')).to_have_text('2')
    expect(page.locator('.feature .hero-save')).to_have_attribute('aria-pressed', 'true')
    page.goto(SITE + '?favs=' + token)
    page.locator('#btnImportCancel').click()
    expect(page.locator('#favCountBadge')).to_have_text('2')
    page.goto(OLD + '?transfer=1')
    assert page.evaluate("JSON.parse(localStorage.getItem('lazyusFavorites'))") == LIST
    other.close()
    check_pagination(ctx)
    check_cached_search(ctx)
    assert not errors, errors
    ctx.close()
    print('Pages browsing, Cairo midnight, RTL, keyboard, filters, downloads, migration and multi-tab library passed.')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            check(browser)
        finally:
            browser.close()

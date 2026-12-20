"""Offline browser checks. Install Chromium with playwright install chromium."""
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright, expect


def run():
    root = Path(__file__).parent
    errors = []
    pending = []
    loading_player = []

    def respond(route):
        url = urlsplit(route.request.url)
        if url.hostname == 'otherhost.example':
            return route.fulfill(content_type='text/html', body='<button>Play</button>')
        if url.hostname == 'slow-player.example':
            loading_player.append(route)
            return
        if url.hostname != 'app.test' or url.path.startswith('/static/'):
            return route.abort()
        if not url.path.startswith('/api/'):
            return route.fulfill(path=root / (url.path[1:] or 'index.html'))
        params = parse_qs(url.query)
        if params.get('q') == ['slow']:
            pending.append(route)
            return
        if url.path.endswith('/home'):
            return route.fulfill(json={'items': []})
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
                       'url': f'https://example.org/ep/{n}'} for n in (10, 2, 1)]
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
        page.wait_for_function("document.querySelector('.backdrop img').naturalWidth > 0")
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
        expect(page.get_by_role('button', name='Open series', exact=True).locator('.type-badge')).to_have_text('series')
        field.fill('partial')
        field.press('Enter')
        expect(cards).to_have_count(6)
        expect(page.locator('#searchStatus a')).to_have_attribute('href', 'https://wecima.tips/')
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
        field.fill('Interstellar')
        field.press('Enter')
        expect(cards).to_contain_text('Listing only')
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
        page.locator('.episode-nav').get_by_text('Previous').click()
        expect(page.locator('.ep-nav-title')).to_have_text('Episode 4')
        page.locator('#modalBackBtn').click()
        expect(page.locator('.choice')).to_have_count(30)
        expect(page.locator('.choice').first).to_have_text('Episode 1')
        page.keyboard.press('Escape')
        field.fill('Dune')
        page.locator('#sourceToggle').click()
        page.locator('#providerEgydead').click()
        expect(cards).to_have_count(2)
        expect(page.locator('#searchStatus a')).to_have_attribute('href', 'https://tv11.egydead.live/?s=Dune')
        cards.filter(has_text='1984').click()
        expect(page.get_by_role('link', name='View announcement')).to_have_attribute('href', 'https://t.me/egydead2/123')
        expect(page.get_by_role('button', name='Watch on Akwam')).to_have_count(0)
        page.keyboard.press('Escape')
        cards.filter(has_text='2024').click()
        expect(page.get_by_role('button', name='Watch on Akwam')).to_be_visible()
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    run()

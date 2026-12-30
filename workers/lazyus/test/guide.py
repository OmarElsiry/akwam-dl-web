"""Search and guide interactions with deterministic catalogue and outage fixtures."""
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / 'dist'
SITE = os.getenv('LAZYUS_TEST_SITE', 'https://lazyus.test').rstrip('/')
SERIES = 'Amber Road'


def episodes(numbers):
    return ''.join(f'<a href="/episode/{200+n}/amber/episode-{n}">حلقة {n}</a>' for n in numbers)


def wecima(entries):
    return '<div id="pm-grid">' + ''.join(
        f'<div class="pm-video-thumb"><a href="/watch.php?vid={code}" title="{name}"></a></div>'
        for code, name in entries) + '</div>'


def check(browser, width, locale):
    errors, held, titles, media = [], {}, [], []
    failures = set()
    ctx = browser.new_context(viewport={'width': width, 'height': 800}, locale=locale, service_workers='block')
    if width < 500:
        ctx.add_init_script("Object.defineProperty(navigator, 'hardwareConcurrency', {value:2})")
    page = ctx.new_page()
    page.set_default_timeout(7000)
    page.on('pageerror', lambda err: errors.append(str(err)))

    def serve(route):
        request = route.request
        u = urlsplit(request.url)
        if request.resource_type in ('media', 'document') and u.hostname != urlsplit(SITE).hostname:
            media.append(request.url)
        if u.hostname != urlsplit(SITE).hostname:
            return route.abort()
        if not u.path.startswith('/catalogue/'):
            if os.getenv('LAZYUS_TEST_SITE'):
                return route.continue_()
            path = DIST / (unquote(u.path[1:]) or 'index.html')
            if path.is_file() and DIST in path.resolve().parents:
                return route.fulfill(path=path)
            return route.fulfill(status=404)
        params = parse_qs(u.query)
        source, action = u.path.split('/')[-2:]

        def html(content):
            return route.fulfill(json={'page': {'html': content}})

        if action == 'search':
            query = params['q'][0]
            if query == 'Solar Cat':
                if source == 'akwam' and params['type'] == ['movie']:
                    return html('<div class="entry-box"><a href="/movie/123/cat" title="Solar Cat 2024"></a></div>')
                if source == 'wecima':
                    held['movie'] = route
                    return
            if query == 'Night Sun':
                if source == 'akwam' and params['type'] == ['movie']:
                    return html('<div class="entry-box"><a href="/movie/126/night" title="Night Sun 2024"></a></div>')
                if source == 'wecima':
                    return html(wecima([('undated', 'فيلم Night Sun مترجم')]))
                if source == 'sahid4u':
                    held['remake'] = route
                    return
            if query == 'Ice River':
                if source == 'akwam' and params['type'] == ['series']:
                    return html('<div class="entry-box"><a href="/series/1/ice" title="Ice River الموسم الأول"></a></div>')
                if source == 'royaldrama':
                    return html('<li><a href="/watch.php?vid=river" title="مسلسل Ice River 2 مترجمة الحلقة 7 السابعة"></a></li>')
                if source == 'sahid4u':
                    held['season'] = route
                    return
            if query == SERIES:
                if source == 'akwam' and params['type'] == ['series']:
                    return html('''<div class="entry-box"><a href="/series/1/first" title="Amber Road الموسم الأول"></a>
                        <span class="year">2020</span></div>
                        <div class="entry-box"><a href="/series/2/second" title="Amber Road الموسم 2"></a>
                        <span class="year">2023</span></div>''')
                if source == 'wecima':
                    if 'initial' not in failures:
                        failures.add('initial')
                        held['series'] = route
                        return
                    return html(series_hits)
                if source == 'sahid4u':
                    return html('''<div class="Thumb--GridItem"><a href="/حلقة-amber-10/"
                        title="مشاهدة مسلسل Amber Road S02E10 مترجمة"></a></div>''')
                if source == 'egydead':
                    return route.fulfill(json={'page': {'results': []}})
            return html('')
        if action == 'title':
            url = unquote(params['url'][0])
            titles.append(url)
            if 'vid=uncertain' in url:
                held['confirmation'] = route
                return
            if 'vid=original' in url:
                return html('<div id="player"><video src="https://s1.downet.net/fixture.mp4" label="720p"></video></div>')
            if '/series/1/' in url:
                return html(episodes([1]))
            if '/series/2/' in url:
                if 'second' not in failures:
                    failures.add('second')
                    return route.fulfill(status=503)
                return html(episodes([10, 2, 1, 2]))
            if 'vid=second' in url:
                return html('''<div class="tabcontent" id="season-2">
                    <a href="/watch.php?vid=ep-2">الحلقة ٢</a>
                    <a href="/watch.php?vid=ep-10">الحلقة ١٠</a></div>''')
            if '/episode/' in url:
                number = url.split('/episode/')[1].split('/')[0]
                return html(f'<a href="/watch/110/{number}/amber">480p</a>')
            if '/movie/' in url:
                return html('<a href="/watch/110/123/cat">480p</a>')
            return html('<div id="player"><iframe src="https://video.example.org/embed"></iframe></div>')
        return route.fulfill(status=503)

    series_hits = wecima([
        ('second', 'مسلسل Amber Road الموسم الثاني مترجم'),
        ('ep-2', 'مسلسل Amber Road الموسم الثاني الحلقة ٢ الثانية'),
        ('ep-10', 'مسلسل Amber Road الموسم الثاني الحلقة ١٠ العاشرة')
    ])
    ctx.route('**/*', serve)
    page.goto(SITE + '/?q=Solar+Cat', wait_until='domcontentloaded')
    cards = page.locator('#resultsGrid .result-item')
    expect(cards).to_have_count(1)
    cards.first.click()
    expect(page.locator('.choice .list-item').first).to_contain_text('Akwam')
    expect(page.locator('.movie-quality')).to_have_count(1)
    page.locator('.movie-quality').focus()
    held.pop('movie').fulfill(json={'page': {'html': wecima([
        ('original', 'فيلم Solar Cat 2024 مترجم HD'), ('dubbed', 'فيلم Solar Cat 2024 مدبلج'),
        ('remake', 'فيلم Solar Cat 1984 مترجم')])}})
    expect(page.locator('.choice .list-item')).to_have_count(3)
    expect(page.locator('.movie-quality')).to_be_focused()
    expect(cards).to_have_count(2)
    expect(page.locator('#modalList')).not_to_contain_text('1984')
    page.keyboard.press('Escape')
    expect(cards.filter(has_text='2024')).to_be_focused()

    # An undated provider can no longer be offered as a match for 2024
    # once a remake makes its identity ambiguous.
    page.locator('#searchInput').fill('Night Sun')
    page.locator('#searchInput').press('Enter')
    current = cards.filter(has_text='2024')
    expect(current).to_contain_text('+1')
    current.click()
    expect(page.locator('.choice .list-item')).to_have_count(2)
    page.locator('.choice .list-item').filter(has_text='Wecima').focus()
    held.pop('remake').fulfill(json={'page': {'html': '''<div class="Thumb--GridItem">
        <a href="/فيلم-شمس-الليل/" title="مشاهدة فيلم Night Sun 1984 مترجم"></a></div>'''}})
    expect(cards).to_have_count(3)
    expect(page.locator('.choice .list-item')).to_have_count(1)
    expect(page.locator('.choice .list-item')).to_contain_text('Akwam')
    expect(page.locator('.choice .list-item')).to_be_focused()
    expect(current).not_to_contain_text('+1')
    expect(page.locator('#resultsGrid .fav-toggle')).to_have_count(3)
    page.keyboard.press('Escape')
    expect(current).to_be_focused()

    # Open during search. Season 2 should neither be fetched early nor get
    # replaced by a delayed Season 1 response after the viewer moves on.
    page.locator('#searchInput').fill(SERIES)
    page.locator('#searchInput').press('Enter')
    show = cards.filter(has_text=SERIES)
    expect(show).to_have_count(1)
    expect(show).to_contain_text('Akwam')
    show.click()
    selector = page.locator('.guide-season')
    rows = page.locator('.guide-episode')
    expect(selector).to_have_value('1')
    expect(rows).to_have_count(1)
    assert not any('/series/2/' in url for url in titles)
    selector.select_option('2')
    retry = page.locator('.guide-retry')
    expect(retry).to_be_visible()
    held.pop('series').fulfill(json={'page': {'html': series_hits}})
    expect(rows).to_have_count(2)
    expect(selector).to_have_value('2')
    retry.click()
    expect(rows).to_have_count(3)
    expect(retry).to_be_hidden()
    assert rows.evaluate_all("rows => rows.map(r => r.dataset.key)") == ['1','2','10']
    assert sum('/series/2/' in url for url in titles) == 2
    assert show.count() == 1
    page.locator('.guide-catalogues').click()
    links = page.locator('.guide-links .list-item')
    season = 'الموسم 2' if locale.startswith('ar') else 'Season 2'
    episode = 'الحلقة ' if locale.startswith('ar') else 'Episode '
    expect(links.filter(has_text='Akwam')).to_contain_text(season)
    expect(links.filter(has_text='Shahid4u')).to_contain_text(season + ' · ' + episode + '10')
    page.locator('.guide-catalogues').click()
    selector.focus()
    for _ in range(5):
        page.keyboard.press('ArrowDown')
        if page.evaluate("document.activeElement.matches('.guide-episode')"):
            break
    expect(rows.first).to_be_focused()
    expect(selector).to_have_value('2')
    search = page.locator('.guide-toolbar input')
    search.fill('٠٢')
    expect(rows).to_have_count(1)
    rows.press('Enter')
    options = page.locator('.episode-provider')
    choices = page.locator('.guide-choices .list-item')
    expect(choices).to_have_text(['Akwam', 'Wecima'])
    expect(rows).to_have_attribute('aria-expanded', 'true')
    expect(options).to_have_count(0)
    assert page.locator('#modalList').evaluate('el => el.scrollWidth <= el.clientWidth')
    page.locator('.guide-choices .fav-toggle').last.click()
    saved = page.evaluate("state.favorites.at(-1)")
    assert saved['source'] == 'wecima' and saved['url'].endswith('vid=ep-2') and saved['type'] == 'episode'
    source = page.locator('.publisher-source')
    choices.first.click()
    expect(source).to_have_attribute('href','https://akwam.ss/episode/202/amber/episode-2')
    chapter = page.locator('.guide-chapter')
    expect(chapter).to_have_text(season + ' · ' + episode + '2')
    expect(page.locator('.episode-auto')).to_contain_text('480p')
    expect(options).to_have_count(1)
    expect(options).to_have_attribute('data-source', 'akwam')
    expect(choices).to_have_count(0)
    expect(page.locator('.guide-navigation select')).to_have_count(0)
    assert not media, media
    page.locator('#modalBackBtn').click()
    expect(rows).to_be_focused()
    choices.last.click()
    expect(source).to_have_attribute('href','https://mywecima1.boats/watch.php?vid=ep-2')
    expect(options).to_have_count(1)
    options.locator('.episode-option').click()
    expect(page.locator('iframe.publisher-frame')).to_have_count(1)
    expect(chapter).to_have_text(season + ' · ' + episode + '2')
    page.locator('#modalBackBtn').click()
    expect(selector).to_have_value('2')
    expect(search).to_have_value('٠٢')
    expect(rows).to_be_focused()
    expect(options).to_have_count(0)
    expect(choices).to_have_text(['Akwam', 'Wecima'])
    choices.last.click()
    options.locator('.episode-option').click()
    page.locator('.guide-navigation button').last.click()
    expect(options).to_have_count(1)
    expect(page.locator('iframe.publisher-frame')).to_have_count(0)
    expect(page.locator('[data-source="wecima"] .fav-toggle')).to_have_attribute('data-url','https://mywecima1.boats/watch.php?vid=ep-10')
    expect(chapter).to_have_text(season + ' · ' + episode + '10')
    page.locator('#modalBackBtn').click()
    expect(rows).to_have_count(3)
    expect(rows.last).to_be_focused()
    page.keyboard.press('Escape')
    expect(show).to_be_focused()
    assert media and set(media) == {'https://video.example.org/embed'}, media

    page.locator('#searchInput').fill(SERIES + ' S02E02')
    page.locator('#searchInput').press('Enter')
    expect(show).to_have_count(1)
    show.click()
    expect(selector).to_have_value('2')
    expect(search).to_have_value('2')
    expect(rows).to_have_count(1)
    expect(rows.first).to_have_attribute('data-key', '2')
    rows.first.click()
    choices.first.click()
    expect(options).to_have_count(1)
    other = 'البحث في مصادر أخرى' if locale.startswith('ar') else 'Find other sources'
    page.locator('.publisher-actions button').filter(has_text=other).click()
    expect(page.locator('#searchInput')).to_have_value(SERIES + ' S02E02')
    expect(show).to_have_count(1)
    show.click()
    expect(selector).to_have_value('2')
    expect(search).to_have_value('2')
    page.locator('#closeModal').click()

    # An unavailable season must never silently switch to a playable
    # episode with the same number from a different season.
    suffix = ' الموسم الرابع الحلقة ٢' if locale.startswith('ar') else ' S04E02'
    page.locator('#searchInput').fill(SERIES + suffix)
    page.locator('#searchInput').press('Enter')
    expect(show).to_have_count(1)
    show.click()
    expect(selector).to_have_value('4')
    expect(page.locator('.guide-status')).to_contain_text('مش متاح' if locale.startswith('ar') else 'unavailable')
    expect(rows).to_have_count(0)
    selector.select_option('2')
    expect(rows).to_have_count(3)
    expect(search).to_have_value('')
    page.locator('#closeModal').click()
    # Two live cards collapse while the second is already open. The late
    # chapter information must reach that dialog and its return target.
    page.locator('#searchInput').fill('Ice River')
    page.locator('#searchInput').press('Enter')
    expect(cards).to_have_count(2)
    cards.filter(has_text='Royal Drama').click()
    expect(rows).to_have_count(1)
    if width < 500:
        # Confirming the season while the player is already open must
        # update its chapter and recovery search without replacing playback.
        rows.first.click()
        expect(source).to_have_attribute('href','https://w13.royal-drama.com/watch.php?vid=river')
        active = source.element_handle()
    held.pop('season').fulfill(json={'page': {'html': '''<div class="Thumb--GridItem">
        <a href="/حلقة-ice-8/" title="مشاهدة مسلسل Ice River S02E08 مترجمة"></a></div>'''}})
    expect(cards).to_have_count(1)
    if width < 500:
        expect(chapter).to_have_text(season + ' · ' + episode + '7')
        assert active.evaluate('el => el.isConnected && el === document.querySelector(".publisher-source")')
        assert page.evaluate('state.activeItem.searchQuery') == 'Ice River S02E07'
        page.locator('#modalBackBtn').click()
    expect(page.locator('#modalTitle')).to_have_text('Ice River')
    expect(selector).to_have_value('2')
    expect(rows).to_have_count(2)
    expect(rows.first).to_have_attribute('data-key','7')
    expect(rows.last).to_have_attribute('data-key','8')
    expect(page.locator('.guide-status')).not_to_contain_text('…')
    page.keyboard.press('Escape')
    expect(cards).to_be_focused()
    # Two unnumbered seasons both contain episode 1. The publisher's
    # delayed tab confirms only the exact address within that tab.
    page.evaluate("""() => {
        const hits = [
            {name:'Harbor Episode 1', source:'royaldrama', type:'episode', url:'https://w13.royal-drama.com/watch.php?vid=uncertain'},
            {name:'Harbor Episode 1', source:'wecima', type:'episode', url:'https://mywecima1.boats/watch.php?vid=another'},
            {name:'Harbor Season 2', source:'akwam', type:'series', url:'https://akwam.ss/series/2/harbor'}
        ];
        SeriesGuide.open([...SearchTitles.group(hits,'Harbor').values()][0]);
    }""")
    selector.select_option('')
    expect(rows).to_have_count(2)
    page.locator('.guide-episode[data-key="royaldrama:1"]').click()
    expect(options).to_have_count(1)
    expect(page.locator('.episode-option')).to_have_count(0)
    held.pop('confirmation').fulfill(json={'page': {'html': '''
        <div class="tabcontent" id="season-1">
            <a href="/watch.php?vid=uncertain">الحلقة 1</a><a href="/watch.php?vid=2">الحلقة 2</a>
        </div><div id="player"><video src="https://s1.downet.net/fixture.mp4" label="720p"></video></div>'''}})
    expect(chapter).to_have_text(('الموسم 1' if locale.startswith('ar') else 'Season 1') + ' · ' + episode + '1')
    expect(page.locator('.episode-option')).to_have_text('720p')
    assert sum('vid=uncertain' in url for url in titles) == 1
    assert page.evaluate('state.activeItem.searchQuery') == 'Harbor S01E01'
    assert chapter.inner_text() in options.locator('.fav-toggle').get_attribute('aria-label')
    page.locator('#modalBackBtn').click()
    expect(selector).to_have_value('1')
    expect(rows).to_have_count(2)
    expect(rows.first).to_be_focused()
    page.keyboard.press('Escape')
    # The guide labels the dub and the player uses the edition explicitly chosen.
    page.evaluate("""() => {
        const hits = [
            {name:'Harbor S01E01 مدبلج', source:'akwam', type:'episode', url:'https://akwam.ss/episode/201/harbor'},
            {name:'Harbor S01E01', source:'wecima', type:'episode', url:'https://mywecima1.boats/watch.php?vid=original'}
        ];
        SeriesGuide.open([...SearchTitles.group(hits,'Harbor').values()][0]);
    }""")
    rows.click()
    expect(choices.first).to_contain_text('مدبلج' if locale.startswith('ar') else 'Dubbed')
    for expected in ['Wecima', 'Akwam']:
        choices.filter(has_text=expected).click()
        expect(options).to_have_count(1)
        expect(page.locator('.episode-option')).to_have_count(1)
        expect(page.locator('.episode-auto')).to_contain_text(expected)
        page.locator('#modalBackBtn').click()
    page.keyboard.press('Escape')
    assert not errors, errors
    ctx.close()
    print(width, 'Merged editions, delayed sources, retry, episode navigation and return focus passed.', flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width, locale in ((320, 'ar-EG'), (1366, 'en-GB')):
            check(browser, width, locale)
        browser.close()

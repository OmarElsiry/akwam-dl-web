"""Offline discovery checks. Exercise the API, concurrent refresh and each catalogue format."""
import asyncio
import os
from datetime import date
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote, unquote

import httpx
import pytest
from requests.exceptions import ReadTimeout
from bs4 import BeautifulSoup

from api import discovery as feed, egydead_ca, faselhd_api, index, mywecima, royaldrama_api, shahid4u_fans
from scripts.refresh_ratings import cinemeta_score, collect


def get_listing(path, *, headers=None):
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=index.app), base_url='http://app.test') as client:
            return await client.get(path, headers=headers)

    return asyncio.run(request())


def test_homepage_cdn_cache_revalidates_by_content(tmp_path, monkeypatch):
    monkeypatch.setattr(index, 'PROJECT_ROOT', str(tmp_path))
    page = tmp_path / 'index.html'
    page.write_text('<script src="app.js?v=1"></script>')
    os.utime(page, (1700000000, 1700000000))
    initial = get_listing('/')
    assert initial.status_code == 200 and initial.content == page.read_bytes()
    assert 's-maxage=86400' in initial.headers['cache-control']
    assert 'max-age=0' in initial.headers['cache-control']
    tag = initial.headers['etag']
    check = {'If-None-Match': f'"old", W/{tag}'}
    cached = get_listing('/?view=movies', headers=check)
    assert cached.status_code == 304 and not cached.content
    assert cached.headers['etag'] == tag
    # Deploys can have the same asset timestamp and change only one digit.
    page.write_text('<script src="app.js?v=2"></script>')
    os.utime(page, (1700000000, 1700000000))
    updated = get_listing('/', headers=check)
    assert updated.status_code == 200 and updated.content == page.read_bytes()
    assert updated.headers['etag'] != tag


def test_retired_image_proxy_does_not_fetch_or_relay_posters(monkeypatch):
    client = Mock(side_effect=AssertionError('Server attempted to download artwork'))
    monkeypatch.setattr(index, 'httpx', SimpleNamespace(AsyncClient=client))
    assert get_listing('/api/proxy-image?url=https://images.test/poster.jpg').status_code == 404
    assert get_listing('/artwork/227-poster.jpg').status_code == 404
    client.assert_not_called()


def test_browser_reuses_versioned_files_but_revalidates_unversioned_scripts():
    html = BeautifulSoup(get_listing('/').text, 'html.parser')
    files = [tag['src'] for tag in html.select('script[src]')]
    files += [tag['href'] for tag in html.select('link[rel=stylesheet]')]
    assert '/app.js' in [path.split('?')[0] for path in files]
    for path in files:
        asset = get_listing('/' + path.lstrip('/'))
        assert asset.is_success and asset.content, path
        assert 'immutable' in asset.headers['cache-control'], path
    assert get_listing('/app.js').headers['cache-control'] == 'no-cache'
    assert get_listing('/download-worker.js').headers['cache-control'] == 'no-cache'
    assert get_listing('/catalog.js?v=old').headers['cache-control'] == 'no-cache'


def test_review_scores_keep_dated_unambiguous_titles_only():
    def binding(**changes):
        values = dict(id='tt1234567', title='Example', type='http://www.wikidata.org/entity/Q11424',
                      item='http://www.wikidata.org/entity/Q1234', year='2010',
                      score='7.9/10', date='2020-01-11T00:00:00Z')
        values.update(changes)
        return {key: {'value': value} for key, value in values.items()}

    assert list(collect([binding(date='2017-04-21', score='5/10'), binding(title='مثال'), binding()])) == [
        ['tt1234567', 'movie', 2010, 7.9, '2020-01-11', 'Q1234', 'Example', 'مثال']]
    assert not list(collect([binding(), binding(score='8.1/10')]))
    assert not list(collect([binding(), binding(year='2009')]))
    assert not list(collect([binding(date='2020-02-31'), binding(date='2999-12-12'),
                             binding(id='nm1234567'), binding(score='91%'), binding(score='11/10')]))
    response = get_listing('/ratings.json')
    assert response.is_success and response.headers['content-type'].startswith('application/json')
    records = response.json()
    assert len({r[0] for r in records}) == len(records) > 0
    assert all(r[1] in {'movie', 'series'} and 1 <= r[3] <= 10 and len(r) >= 7 for r in records)


def test_supplemental_ratings_require_an_explicit_score_and_matching_identity():
    item = dict(id='tt1234567', name='Example', type='series', releaseInfo='2022–', imdbRating='8.1')
    assert cinemeta_score(item, 'series', 'tt1234567') == [
        'tt1234567', 'series', 2022, 8.1, date.today().isoformat(), 'cinemeta', 'Example']
    assert cinemeta_score(item, 'movie') is None
    assert cinemeta_score(item, 'series', 'tt9876543') is None
    assert cinemeta_score(None, 'series') is None
    for change in (dict(imdbRating='', rating=9), dict(imdbRating='0'), dict(imdbRating='10.1'),
                   dict(imdbRating='85%'), dict(imdb_id='tt9999999'), dict(name=' '),
                   dict(releaseInfo='2999'), dict(releaseInfo='unknown'), dict(id='missing')):
        assert cinemeta_score({**item, **change}, 'series') is None


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=1700000000)
    clock.time = lambda: clock.now
    monkeypatch.setattr(feed, 'time', clock)
    monkeypatch.setattr(index, 'time', clock)
    return clock


def movie(number=1, **fields):
    return dict({'name': f'Film {number}', 'type': 'movie', 'url': f'https://akwam.ss/movie/{number}',
                 'poster': 'https://img-akwam.dl365s.com/cover.jpg'}, **fields)


def test_camera_editions_are_skipped_before_deduplication_and_the_section_limit():
    excluded = [movie(quality=label) for label in (
        'CAM', 'HDTS', 'hdTc', 'CAMRip', 'HD CAM', 'HD.TS', 'HD-TC', 'HDCAMRip',
        'HD_TS 1080p', 'HD\u200fTC', 'نسخةCAM', 'ＨＤＴＳ', '720p HDTC', 'HD–TC')]
    excluded.extend([movie(name='Film [CAM]'), movie(badges=[{'label':'HDTS'}]),
                     movie(url='https://akwam.ss/movie/27/film-HD%20TC')])
    good = movie(name='The Cameraman', quality='HDTV', summary='Uses a dash cam',
                 poster='https://img-akwam.dl365s.com/CAM.jpg')
    movies = [good, movie(2, name='Camila'), movie(3, name='Webcam'), movie(4, quality='WEB-DL')]
    movies.extend(movie(i) for i in range(5, 15))
    rows = feed._sections('akwam', 'movies', excluded + movies)['movies']
    assert [r['url'] for r in rows] == [r['url'] for r in movies[:feed.LIMIT]]
    assert rows[0]['name'] == 'The Cameraman'


def test_badges_outside_the_title_and_search_isolation(monkeypatch):
    markup = '''<div class="entry-box"><span class="label quality">HDTS</span>
        <a href="/movie/7/film"><img src="https://img-akwam.dl365s.com/7.jpg">
        <h3 class="entry-title">Film</h3></a></div>'''
    response = SimpleNamespace(url='https://akwam.ss/movies', content=markup.encode(), raise_for_status=lambda: None)
    assert not feed.akwam._links(response, 'movie', listing=True)
    assert feed.akwam._links(response, 'movie')[0]['name'] == 'Film'
    grid = '''<h1><mark>Film</mark></h1><ul id="pm-grid"><li class="col-md-3" data-video-id="9">
        <div class="pm-video-thumb"><a href="/watch.php?vid=film" title="Film HD">
        <div class="pm-video-labels"><div class="ribon"><span class="hot">HDCAM</span></div></div>
        <img src="/film.jpg"></a></div></li></ul>'''
    monkeypatch.setattr(mywecima, 'page', lambda *_: BeautifulSoup(grid, 'html.parser'))
    assert not mywecima.browse('movies')
    assert mywecima.search('Film')[0]['name'] == 'Film HD'
    assert not royaldrama_api._parse_grid(grid, 'movie')
    assert royaldrama_api._parse_grid(grid, suggestions=True)[0]['name'] == 'Film HD'
    card = BeautifulSoup('''<section data-home-section="movies"><article class="cinema-card">
        <span class="cinema-quality">HD-TC</span><img src="/film.jpg"><div class="cinema-card-caption">
        <h3><a href="/movie-18/">Film</a></h3></div></article></section>''', 'html.parser')
    assert not faselhd_api._catalog_cards(card, discovery=True)
    assert faselhd_api._catalog_cards(card)[0]['name'] == 'Film'
    box = BeautifulSoup('''<div class="Thumb--GridItem"><span data-quality="CAM"></span>
        <a href="/فيلم-film/" title="فيلم Film"><img src="/film.jpg"></a></div>''', 'html.parser')
    monkeypatch.setattr(shahid4u_fans, '_fetch_page', lambda *_: box)
    assert not shahid4u_fans.browse('movies')
    assert next(shahid4u_fans._grid(box))[2] == 'Film'
    records = [{'id':1, 'name':'Film', 'model_type':'title', 'video_quality':'HDTS'},
               {'id':2, 'name':'HDTC - مترجم Film 2026', 'model_type':'title'},
               {'id':3, 'name':'HD - مترجم Film 2026', 'model_type':'title', 'year':2026}]
    section = {'slug':'Movies', 'content':{'data':records}}
    monkeypatch.setattr(egydead_ca, '_loader', lambda *_: {'channel':{'content':{'data':[section]}}})
    assert [c['url'] for c in egydead_ca.homepage()] == ['https://egydead.ca/titles/3/film']
    assert len(egydead_ca.cards(records)) == 3


def test_only_fixed_sources_and_public_metadata(monkeypatch, clock):
    bad = [None, {}, movie(name=None), movie(type='episode'), movie(catalogue_only=True),
           movie(url='https://akwam.ss@other.test/movie/4'), movie(url='https://akwam.ss/watch/4'),
           movie(url='https://akwam.ss/movie/4?token=secret'), movie(poster='javascript:alert()'),
           movie(poster='https://image.tmdb.org.evil.example/1'), movie(poster='https://[invalid/')]
    good = movie(year=2026, cookies='secret', servers=['secret'], genres=['Drama', 'Comedy', 'Third'])
    more = [movie(i) for i in range(2, 22)]
    read = Mock(return_value=bad + [good, good] + more)
    monkeypatch.setitem(feed.PROVIDERS, 'akwam', {'movies': feed.Listing(read)})
    assert get_listing('/api/discover/unknown').status_code == 404
    assert not read.called
    response = get_listing('/api/discover/akwam?url=https://other.test')
    assert response.status_code == 200 and 's-maxage=900' in response.headers['cache-control']
    assert 'secret' not in response.text
    data = response.json()
    assert data['source'] == 'akwam' and not data['partial']
    row = data['sections']['movies']
    assert row['updated'] == clock.now and len(row['items']) == feed.LIMIT
    assert row['items'][0] == movie(source='akwam', year='2026', genres=['Drama', 'Comedy'])
    assert row['items'][1]['name'] == 'Film 2'
    read.assert_called_once_with()


def test_cache_lifetime_and_independent_recovery(monkeypatch, clock):
    movies = Mock(side_effect=[[movie()], RuntimeError('outage'), [movie(2)]])
    series = Mock(return_value=[movie(name='Show', url='https://akwam.ss/series/9', type='series')])
    monkeypatch.setitem(feed.PROVIDERS, 'akwam', {'movies': feed.Listing(movies), 'series': feed.Listing(series)})
    path = '/api/discover/akwam'
    first = get_listing(path).json()
    clock.now += feed.REFRESH - 1
    cached = get_listing(path)
    assert cached.json() == first and 's-maxage=1' in cached.headers['cache-control']
    clock.now += 1
    partial = get_listing(path)
    assert partial.json()['partial'] and f's-maxage={feed.RETRY}' in partial.headers['cache-control']
    snapshot = partial.json()['sections']
    assert snapshot['movies'] == first['sections']['movies']
    assert snapshot['series']['updated'] == clock.now
    clock.now += feed.RETRY - 1
    assert get_listing(path).json()['sections'] == snapshot
    clock.now += 1
    recovered = get_listing(path).json()
    assert not recovered['partial'] and recovered['sections']['movies']['items'][0]['name'] == 'Film 2'
    assert movies.call_count == 3 and series.call_count == 2


def test_never_refresh_an_expired_snapshot_with_empty_data(monkeypatch, clock):
    read = Mock(side_effect=[[movie()], [], []])
    monkeypatch.setitem(feed.PROVIDERS, 'akwam', {'movies': feed.Listing(read)})
    first = get_listing('/api/discover/akwam').json()['sections']
    clock.now += feed.REFRESH
    assert get_listing('/api/discover/akwam').json()['sections'] == first
    clock.now += feed.MAX_AGE - feed.REFRESH
    response = get_listing('/api/discover/akwam')
    assert response.status_code == 503 and response.headers['cache-control'] == 'no-store'
    assert 'Film 1' not in response.text


def test_slow_page_is_shared_and_does_not_block_a_healthy_page(monkeypatch):
    ready, release = Event(), Event()

    def delayed():
        ready.set()
        assert release.wait(3)
        return [movie(name='Show', type='series', url='https://akwam.ss/series/42')]

    slow = Mock(side_effect=delayed)
    fast = Mock(return_value=[movie()])
    pages = {'series': feed.Listing(slow), 'movies': feed.Listing(fast)}
    monkeypatch.setitem(feed.PROVIDERS, 'akwam', pages)
    monkeypatch.setattr(feed, 'TIMEOUT', 0.1)

    async def concurrent():
        try:
            results = await asyncio.gather(*(feed.discover('akwam') for _ in range(12)))
            assert ready.is_set() and all(d['partial'] and set(d['sections']) == {'movies'} for d in results)
        finally:
            release.set()
        assert 'series' in (await feed.discover('akwam'))['sections']

    asyncio.run(concurrent())
    assert fast.call_count == slow.call_count == 1


def test_akwam_arabic_listing(monkeypatch):
    markup = ''.join(f'''<div class="entry-box"><a href="/movie/{n}/title">
        <img data-src="https://img-akwam.dl365s.com/{n}.jpg"><h2 class="entry-title">{name}</h2>
        <span class="badge-secondary">2025</span><span class="badge-light">دراما</span></a></div>'''
        for n, name in enumerate(('مدبلج', 'Dubbed', 'فيلم عربي'), start=1))
    response = SimpleNamespace(url='https://akwam.ss/movies?section=29', content=markup.encode(),
                               raise_for_status=lambda: None)
    get = Mock(return_value=response)
    monkeypatch.setattr('api.akwam_api.safe_get', get)
    rows = feed._sections('akwam', 'arabic', feed.akwam.browse('arabic'))
    assert get.call_args.args == (response.url,)
    assert len(rows['arabic']) == 1 and rows['arabic'][0]['genres'] == ['دراما']


def test_supplement_can_arrive_and_expire_separately(monkeypatch, clock):
    main = Mock(return_value=[movie()])
    arabic = Mock(return_value=[movie(2, name='فيلم عربي')])
    pages = {'movies': feed.Listing(main), 'arabic': feed.Listing(arabic)}
    monkeypatch.setitem(feed.PROVIDERS, 'akwam', pages)
    path = '/api/discover/akwam'
    assert get_listing(path + '?group=unknown').status_code == 404
    assert set(get_listing(path + '?group=main').json()['sections']) == {'movies'}
    assert not arabic.called
    clock.now += 15
    assert set(get_listing(path + '?group=arabic').json()['sections']) == {'arabic'}
    assert set(get_listing(path).json()['sections']) == {'movies', 'arabic'}
    assert main.call_count == arabic.call_count == 1
    clock.now += feed.REFRESH - 15
    get_listing(path)
    assert main.call_count == 2 and arabic.call_count == 1


def test_slow_arabic_category_uses_only_akwam_homepage_movies(monkeypatch):
    path = '/movie/89/فيلم'
    markup = ''.join(f'''<section class="entry-box"><a href="{link}">
        <img src="https://img-akwam.dl365s.com/movie.jpg"><span class="entry-title">{title}</span>
        </a></section>''' for link, title in [(path, 'فيلم عربي'), (quote(path), 'فيلم عربي'),
                                               ('/series/55', 'مسلسل'), ('/movie/1', 'Dubbed مدبلج')])
    home = SimpleNamespace(url='https://akwam.ss/one', content=markup.encode(), raise_for_status=lambda: None)
    fetch = Mock(side_effect=[ReadTimeout(), home])
    monkeypatch.setattr('api.akwam_api.safe_get', fetch)
    rows = feed._sections('akwam', 'arabic', feed.akwam.browse('arabic'))
    assert [r['name'] for r in rows['arabic']] == ['فيلم عربي']
    assert [c.args[0] for c in fetch.call_args_list] == ['https://akwam.ss/movies?section=29', home.url]


def test_faselhd_home_and_trends_keep_exact_native_title(monkeypatch):
    markup = '''<section data-home-section="movies"><article class="cinema-card"><img src="/art.webp">
        <div class="cinema-card-caption"><h3><a href="/movie-42/">فيلم New 2026 مترجم</a></h3></div></article></section>
        <section data-home-section="series"><article class="cinema-card"><img data-src="/show.webp">
        <div class="cinema-card-meta"><span>2025</span></div>
        <div class="cinema-card-caption"><h3><a href="/series-11/">مسلسل Show</a></h3></div></article></section>'''
    monkeypatch.setattr(faselhd_api, '_load_catalog', lambda url: (url, BeautifulSoup(markup, 'html.parser')))
    home = feed.faselhd.get_latest()
    popular = dict(home[0], url='https://faselhd.online/popular-9/', slug='popular-9', id=1000000009)
    monkeypatch.setitem(feed.PROVIDERS, 'faselhd', {'trending': feed.Listing(lambda: [popular, home[0]]),
                                                   'home': feed.Listing(lambda: home)})
    rows = asyncio.run(feed.discover('faselhd'))['sections']
    assert [i['slug'] for i in rows['movies']['items']] == ['popular-9', 'movie-42']
    assert rows['movies']['items'][1]['post_id'] == 1000000042
    assert rows['series']['items'][0]['year'] == '2025'


def test_egydead_channel_uses_the_private_reader_and_combines_new_with_popular(monkeypatch):
    def section(slug, ids):
        return {'slug': slug, 'content': {'data': [
            {'id': i, 'model_type': 'title', 'is_series': slug == 'series', 'name': f'Title {i}',
             'poster': f'/storage/title-posters/{i}.jpg', 'backdrop': 'https://image.tmdb.org/t/p/w1280/a.jpg',
             'description': 'Story', 'runtime': 89, 'videos': [{'src': 'hidden'}]} for i in ids]}}
    rows = [section('trending', [1, 2]), section('Movies', [3, 1]), section('series', [4]), section('other', [5])]
    endpoint = 'https://lazyus-egydead-catalogue.example.workers.dev'
    monkeypatch.setenv('EGYDEAD_CATALOGUE_URL', endpoint)
    monkeypatch.setenv('EGYDEAD_CATALOGUE_TOKEN', 'fixture')
    post = Mock(return_value=httpx.Response(200, json={'channel': {'content': {'data': rows}}}))
    monkeypatch.setattr(httpx, 'post', post)
    data = feed._sections('egydead', 'home', egydead_ca.homepage())
    assert post.call_args.kwargs['json'] == {'path': '/'}
    assert [i['name'] for i in data['movies']] == ['Title 1', 'Title 3', 'Title 2']
    assert data['movies'][0]['summary'] == 'Story' and data['movies'][0]['runtime'] == 89
    assert data['series'][0]['name'] == 'Title 4' and 'hidden' not in str(data)


def test_sahid4u_uses_one_card_for_a_run_of_episodes(monkeypatch):
    markup = ''.join(f'''<div class="Thumb--GridItem">
        <a href="/مشاهدة-مسلسل-example-{n}/" title="مشاهدة مسلسل Example الموسم الاول الحلقة {n} مترجمة شاهد فور يو">
        <span data-lazy-style="--image: url(/show.jpg);"></span><span class="year">( 2026 )</span></a></div>'''
        for n in [9, 8, 7])
    fetch = Mock(return_value=BeautifulSoup(markup, 'html.parser'))
    monkeypatch.setattr(shahid4u_fans, '_fetch_page', fetch)
    shows = feed._sections('sahid4u', 'series', shahid4u_fans.browse('series'))['series']
    assert unquote(fetch.call_args.args[0]).endswith('/category/مسلسلات-اجنبي/')
    assert len(shows) == 1 and shows[0]['name'] == 'Example' and shows[0]['year'] == '2026'
    assert shows[0]['url'].endswith('-9/') and shows[0]['poster'] == 'https://shahid4u.fans/show.jpg'
    assert not shahid4u_fans.browse('movies')


def test_wecima_and_royaldrama_use_current_title_links_and_runtime(monkeypatch):
    markup = '''<ul id="pm-grid"><li class="col-md-3 pm-video-thumb"><a href="/watch.php?vid=abc" title="فيلم Example">
        <img data-src="/cover.jpg"></a><span class="pm-label-duration">1:24:40</span></li></ul>'''
    monkeypatch.setattr(httpx, 'get', lambda *a, **kw: httpx.Response(200, text=markup))
    monkeypatch.setattr(royaldrama_api, '_fetch', lambda _: markup)
    for source, records, origin in [('wecima', mywecima.browse('movies'), mywecima.ORIGINS[0]),
                                    ('royaldrama', royaldrama_api.get_movies(), royaldrama_api.BASE)]:
        card = feed._sections(source, 'movies', records)['movies'][0]
        assert card['url'] == origin + '/watch.php?vid=abc'
        assert card['poster'] == origin + '/cover.jpg' and card['runtime'] == 84
    assert mywecima._watch_link('https://myweciima.cam/watch.php?vid=abc', '') == mywecima.ORIGINS[0] + '/watch.php?vid=abc'

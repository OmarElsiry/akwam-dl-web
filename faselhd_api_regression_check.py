"""Regression checks for FaselHD's public catalog and player adapters."""

import asyncio
from unittest.mock import patch
from urllib.parse import quote

import requests

from api.faselhd_api import CATALOG_URL, FaselhdAPI
import api.index as api_index


def response(text, url, status=200):
    result = requests.Response()
    result.status_code = status
    result.url = url
    result._content = text.encode()
    result.encoding = 'utf-8'
    return result


def check_catalog(api):
    movie_slug = quote('فيلم-example-2026-41-مترجم')
    series_slug = quote('مسلسل-example-42')
    episode_path = 'مسلسل-example-42-الموسم-1-الحلقة-1-مترجمة'
    episode_slug = quote(episode_path)
    episode_url = f'{CATALOG_URL}/{episode_slug}/'
    poster_url = f'{CATALOG_URL}/public/upload/cover/example.webp'
    movie_card = f'''
        <div class="list-movie">
            <div class="media-cover" data-src="{poster_url}"></div>
            <a class="list-title" href="/{movie_slug}/">فيلم Example</a>
            <a class="list-category">أفلام أجنبية</a>
        </div>
    '''
    season = f'''
        <div class="season-list">
            <div class="seasons"><a aria-controls="season-1">الموسم 1</a></div>
            <div id="season-1">
                <a href="{episode_url}"><div class="episode">الحلقة 1</div></a>
            </div>
        </div>
    '''
    player = '''
        <meta name="csrf-token" content="fixture-token">
        <section data-watch-player data-player-locked="false">
            <button class="cinema-server" data-embed="100">
                <span class="cinema-server-copy">Example Host</span>
            </button>
            <button class="cinema-server" data-embed="101">Offline</button>
            <button class="cinema-server" data-embed="102" disabled>Disabled</button>
        </section>
    '''

    def detail(slug, title, shortlink):
        return f'''
            <meta property="og:url" content="{CATALOG_URL}/{slug}/">
            <meta property="og:image" content="{poster_url}">
            <h1>{title}</h1>
            <input data-shortlink-input value="{CATALOG_URL}/{shortlink}">
        '''

    def get(url, **kwargs):
        if 'q=Show&' in url:
            return response(f'''<div class="list-movie">
                <a class="list-title" href="/{series_slug}/">مسلسل Show مترجم</a>
            </div>''', url)
        if 'q=Example+Part+' in url:
            return response('<div class="app-section"><p role="status">لم نعثر على نتائج</p></div>', url)
        if 'q=example&' in url:
            return response(movie_card.replace('فيلم Example', 'فيلم Example: Part Two')
                            + movie_card.replace(movie_slug, 'another-movie-44'), url)
        if 'q=Example' in url:
            return response(movie_card, url)
        if 'q=Missing' in url:
            return response('<div class="app-section"><p role="status">لم نعثر على نتائج مطابقة</p></div>', url)
        if 'q=Blocked' in url:
            return response('Access denied', url, status=403)
        if url.endswith('/?p=41'):
            return response(detail(movie_slug, 'فيلم Example', '?p=41') + player,
                            f'https://catalog.fasel4hdx.space/{movie_slug}/')
        if url.endswith(f'/{series_slug}/'):
            return response(detail(series_slug, 'مسلسل Example', '?p=42') + season, url)
        if url == episode_url or url.endswith('/?e=43'):
            return response(detail(episode_slug, 'الحلقة 1', '?e=43'), url)
        raise AssertionError(f'unexpected URL: {url}')

    def post(url, data, **kwargs):
        assert url == 'https://catalog.fasel4hdx.space/ajax/embed'
        assert kwargs['headers']['X-CSRF-Token'] == 'fixture-token'
        assert kwargs['allow_redirects'] is False
        if data == {'id': '100'}:
            return response('<iframe src="//player.example/embed/1"></iframe>', url)
        assert data == {'id': '101'}
        return response('Forbidden', url, status=403)

    with (patch('api.faselhd_api.safe_get', side_effect=get),
          patch('api.faselhd_api.safe_post', side_effect=post) as publish,
          patch('api.faselhd_api.faselhd_si.movies', return_value=[])):
        result, = api.search('Example')
        assert result['thumbnail'] == poster_url
        assert result['type'] == 'movie'
        assert result['id'] == 1_000_000_041
        film, = api.search('Example Part Two')
        assert film['name'] == 'فيلم Example: Part Two'
        assert not api.search('Example Part Three')
        for query in ('Show S01E01', 'مسلسل Show الموسم الأول الحلقة 1', 'Show Episode 1'):
            entry, = api.search(query)
            assert entry['url'] == episode_url and entry['episode'] == 1 and entry['type'] == 'episode'
        for query in ('Show Season 2 Episode 1', 'Show S01E11'):
            show, = api.search(query)
            assert show['type'] == 'series'
        assert api.search('Missing') == []
        assert not api.search(f'https://faselhd.online.example/{movie_slug}/')
        assert not api.search(f'{CATALOG_URL}/{movie_slug}%2Fevil')
        direct, = api.search(episode_url + '?ref=unused')
        assert direct['type'] == 'episode' and direct['url'] == episode_url
        assert direct['name'] == 'الحلقة 1' and direct['id'] == 2_000_000_043
        try:
            api.search('Blocked')
        except requests.HTTPError as error:
            assert error.response.status_code == 403
        else:
            raise AssertionError('a blocked page must surface as a provider failure')

        title = api.get_post_detail(result['id'])
        server, = title['servers']
        assert server['name'] == 'Example Host'
        assert server['embed_url'] == 'https://player.example/embed/1'
        assert title['server_status'] == 'partial'
        assert publish.call_count == 2
        series = api.get_series_structure(series_slug)
        season, = series['seasons']
        assert season['season_number'] == season['number'] == 1
        episode, = season['episodes']
        assert episode['slug'] == episode_slug
        episode_title = api.get_post_detail(0, episode['slug'])
        assert api.get_post_detail(0, episode_path) == episode_title
        assert episode_title['id'] == 2_000_000_043
        assert episode_title['type'] == 'episode'
        assert episode_title['server_status'] == 'none'
        assert api.get_post_detail(episode_title['id']) == episode_title
        assert api.get_post_detail(0, 'https://unrelated.example/path') is None


def run():
    media_url = "https://govid.live/video-218062.m3u8?token=short-lived"
    encoded = media_url.encode().hex()

    def fake_get(url, **_kwargs):
        if "/play/" in url:
            return response('<iframe src="https://govid.live/e/218062/"></iframe>', url)
        if "/e/218062/" in url:
            return response(f'<script>const RenamedToken = "{encoded}";</script>', url)
        if "/d/218062/" in url:
            return response("<html>download</html>", url)
        raise AssertionError(f"unexpected URL: {url}")

    api = FaselhdAPI()
    check_catalog(api)
    with patch("api.faselhd_api.safe_get", side_effect=fake_get):
        play = api.resolve_govid_embed("https://govid.live/play/opaque/", None)
        download = api.resolve_govid_embed("https://govid.live/d/218062/", None)
        assert api.resolve_govid_embed("https://player.example/embed/1", None) is None

    assert play == {"url": media_url, "type": "hls"}, play
    assert download == {"url": media_url, "type": "hls"}, download

    async def check_servers_endpoint_uses_post_page_lookup():
        expected = [{"name": "Server 1", "embed_url": "https://govid.live/play/1/"}]
        with patch.object(
            api_index.faselhd,
            "get_post_detail",
            return_value={"servers": expected},
        ) as detail_lookup:
            response = await api_index.faselhd_get_servers(432690)
        detail_lookup.assert_called_once_with(432690)
        assert response == {"servers": expected}, response

    asyncio.run(check_servers_endpoint_uses_post_page_lookup())
    print("FaselHD catalog and player regression checks passed")


if __name__ == "__main__":
    run()
